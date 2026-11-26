"""假維斯通訊協定的資料模型。

這是整個系統通訊格式的「唯一來源」：
- core 直接 import 使用
- 前端使用的 TypeScript 型別由此匯出的 JSON Schema 產生（見 scripts/）

修改任何模型後，請執行：
    python -m jarvis_protocol.export_schema
    npm run gen:ts
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

PROTOCOL_VERSION = 1


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class _Base(BaseModel):
    # json_schema_serialization_defaults_required：讓匯出的 schema（及 TS 型別）把
    # 有預設值的欄位（例如 type）也標為必填，前端送出訊息時一定要帶。
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


# ---------------------------------------------------------------------------
# 列舉
# ---------------------------------------------------------------------------


class RobotState(str, Enum):
    """機器人的全域狀態，由 core 維護並廣播。"""

    idle = "idle"  # 待機
    listening = "listening"  # 正在聆聽使用者
    thinking = "thinking"  # 正在思考/呼叫模型
    speaking = "speaking"  # 正在說話
    sleeping = "sleeping"  # 休眠（螢幕可調暗）
    error = "error"  # 發生錯誤
    # 註：「離線」是前端自行判斷（與 core 斷線），不由 core 送出。


class Emotion(str, Enum):
    """臉部表情。"""

    neutral = "neutral"
    happy = "happy"
    sad = "sad"
    surprised = "surprised"
    angry = "angry"
    sleepy = "sleepy"
    thinking = "thinking"
    confused = "confused"


class ClientRole(str, Enum):
    """連線到 core 的客戶端角色。"""

    face = "face"  # 手機（臉）
    body = "body"  # 平板（身體）
    debug = "debug"  # 開發/除錯工具


class TouchGesture(str, Enum):
    tap = "tap"
    double_tap = "double_tap"
    long_press = "long_press"
    swipe_left = "swipe_left"
    swipe_right = "swipe_right"
    swipe_up = "swipe_up"
    swipe_down = "swipe_down"


# ---------------------------------------------------------------------------
# 狀態快照
# ---------------------------------------------------------------------------


class RobotSnapshot(_Base):
    """機器人當前完整狀態。前端只要拿到最新快照就能正確渲染。"""

    revision: int = Field(0, ge=0, description="每次狀態變更遞增，用於前端判斷新舊")
    state: RobotState = RobotState.idle
    emotion: Emotion = Emotion.neutral
    caption: str = Field("", description="目前顯示/說出的文字（字幕）")
    updated_at: datetime = Field(default_factory=_utcnow)


# ---------------------------------------------------------------------------
# 客戶端 → core
# ---------------------------------------------------------------------------


class HelloMessage(_Base):
    """連線後第一個訊息，宣告身分。"""

    type: Literal["hello"] = "hello"
    role: ClientRole
    protocol_version: int = PROTOCOL_VERSION
    device_name: str | None = None


class TouchMessage(_Base):
    """觸控事件。座標為 0~1 的相對位置。"""

    type: Literal["touch"] = "touch"
    gesture: TouchGesture
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    target: str | None = Field(None, description="被觸控的 UI 元件 id（若有）")


class TextInputMessage(_Base):
    """文字輸入（例如平板上打字，或前端已完成的語音辨識結果）。"""

    type: Literal["text_input"] = "text_input"
    text: str = Field(min_length=1, max_length=4000)


class PingMessage(_Base):
    type: Literal["ping"] = "ping"
    nonce: str | None = None


ClientMessage = Annotated[
    Union[HelloMessage, TouchMessage, TextInputMessage, PingMessage],
    Field(discriminator="type"),
]

# ---------------------------------------------------------------------------
# core → 客戶端
# ---------------------------------------------------------------------------


class WelcomeMessage(_Base):
    """回應 hello，附上目前狀態快照。"""

    type: Literal["welcome"] = "welcome"
    client_id: str
    protocol_version: int = PROTOCOL_VERSION
    snapshot: RobotSnapshot


class StateMessage(_Base):
    """狀態變更廣播。"""

    type: Literal["state"] = "state"
    snapshot: RobotSnapshot


class PongMessage(_Base):
    type: Literal["pong"] = "pong"
    nonce: str | None = None


class ErrorMessage(_Base):
    type: Literal["error"] = "error"
    code: str
    message: str


ServerMessage = Annotated[
    Union[WelcomeMessage, StateMessage, PongMessage, ErrorMessage],
    Field(discriminator="type"),
]

client_message_adapter: TypeAdapter[ClientMessage] = TypeAdapter(ClientMessage)
server_message_adapter: TypeAdapter[ServerMessage] = TypeAdapter(ServerMessage)


def parse_client_message(raw: str | bytes) -> ClientMessage:
    """解析客戶端送來的 JSON 字串，格式錯誤時拋出 pydantic.ValidationError。"""
    return client_message_adapter.validate_json(raw)


def parse_server_message(raw: str | bytes) -> ServerMessage:
    return server_message_adapter.validate_json(raw)
