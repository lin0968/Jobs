"""各能力的後端介面。新增推論引擎時：實作對應介面並在 registry.py 註冊。"""

from __future__ import annotations

from typing import Protocol

from ..schemas import ChatMessage


class LLMBackend(Protocol):
    name: str

    async def chat(self, messages: list[ChatMessage], **kwargs: object) -> str: ...


class STTBackend(Protocol):
    name: str

    async def transcribe(self, audio: bytes, mime_type: str | None = None, language: str | None = None) -> str: ...


class TTSBackend(Protocol):
    name: str

    async def synthesize(self, text: str, voice: str | None = None, fmt: str = "wav") -> bytes: ...


# TODO: VisionBackend（人臉偵測/辨識、影像描述）
