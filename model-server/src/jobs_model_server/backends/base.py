"""後端介面。每種能力（LLM / STT / TTS）一個抽象類別，具體後端以 `@register` 註冊。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, ClassVar


class BackendError(Exception):
    """後端錯誤；`status` 會成為 HTTP 狀態碼，`body` 若有則原樣回給呼叫端（上游錯誤透傳）。"""

    def __init__(self, message: str, status: int = 502, body: Any = None, code: str = "backend_error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.body = body
        self.code = code


class Backend(ABC):
    kind: ClassVar[str]
    name: ClassVar[str]

    def __init__(self, route: str, options: dict[str, Any]):
        self.route = route
        self.options = dict(options)

    async def health(self) -> dict[str, Any]:
        """回傳 `{"ok": bool, ...}`；預設視為可用。"""
        return {"ok": True}

    async def aclose(self) -> None:
        """釋放資源（HTTP 連線、模型…）。"""


class LLMBackend(Backend):
    kind = "llm"

    @abstractmethod
    async def chat(self, body: dict[str, Any]) -> dict[str, Any]:
        """非串流：回傳 OpenAI `chat.completion` 物件。"""

    @abstractmethod
    async def chat_stream(self, body: dict[str, Any]) -> AsyncIterator[bytes]:
        """串流：回傳 SSE 位元組的非同步迭代器（`data: {...}\\n\\n` … `data: [DONE]\\n\\n`）。

        實作須在回傳迭代器「之前」完成連線與狀態檢查，讓錯誤能以一般 HTTP 錯誤回覆。
        """


@dataclass
class TranscriptionRequest:
    audio: bytes
    filename: str
    content_type: str | None
    model: str
    language: str | None = None
    prompt: str | None = None
    temperature: float | None = None


class STTBackend(Backend):
    kind = "stt"

    @abstractmethod
    async def transcribe(self, req: TranscriptionRequest) -> str:
        """回傳辨識出的文字。"""


@dataclass
class SpeechRequest:
    input: str
    model: str
    voice: str = "default"
    response_format: str = "wav"
    speed: float | None = None


@dataclass
class SpeechResult:
    audio: bytes
    media_type: str


class TTSBackend(Backend):
    kind = "tts"

    @abstractmethod
    async def synthesize(self, req: SpeechRequest) -> SpeechResult:
        """回傳音檔位元組與 MIME 類型。"""


# kind -> backend 名稱 -> 類別
_REGISTRY: dict[str, dict[str, type[Backend]]] = {"llm": {}, "stt": {}, "tts": {}}


def register(cls: type[Backend]) -> type[Backend]:
    _REGISTRY[cls.kind][cls.name] = cls
    return cls


def backend_class(kind: str, name: str) -> type[Backend]:
    try:
        return _REGISTRY[kind][name]
    except KeyError:
        raise ValueError(f"未知的 {kind} 後端 {name!r}；可用：{sorted(_REGISTRY[kind])}") from None


def available_backends() -> dict[str, list[str]]:
    return {k: sorted(v) for k, v in _REGISTRY.items()}
