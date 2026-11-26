"""core → hardware 的指令格式（HTTP POST /commands）。

硬體尚未決定，這裡只定義通用、抽象的指令；具體的部位與動作清單之後依實際機構調整。
"""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


class LedPattern(str, Enum):
    solid = "solid"
    breathe = "breathe"
    blink = "blink"
    off = "off"


class LedCommand(_Base):
    type: Literal["led"] = "led"
    target: str = Field("all", description="燈條/燈號 id，all 代表全部")
    color: str = Field("#4fd1ff", pattern=r"^#[0-9a-fA-F]{6}$")
    brightness: float = Field(1.0, ge=0, le=1)
    pattern: LedPattern = LedPattern.solid


class MotionCommand(_Base):
    type: Literal["motion"] = "motion"
    part: str = Field(description="部位 id，例如 head、arm_left（依實際機構定義）")
    action: str = Field(description="動作名稱，例如 nod、shake、wave、rest")
    speed: float = Field(0.5, ge=0, le=1)


class StopCommand(_Base):
    """緊急停止所有動作。"""

    type: Literal["stop"] = "stop"


HardwareCommand = Annotated[Union[LedCommand, MotionCommand, StopCommand], Field(discriminator="type")]

hardware_command_adapter: TypeAdapter[HardwareCommand] = TypeAdapter(HardwareCommand)
