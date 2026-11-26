"""佔位後端：不需任何模型，用來測通整條流程。"""

from __future__ import annotations

import io
import wave

from ..schemas import ChatMessage


class EchoLLM:
    name = "echo"

    async def chat(self, messages: list[ChatMessage], **kwargs: object) -> str:
        last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        return f"你說：{last_user}"


class EchoSTT:
    name = "echo"

    async def transcribe(self, audio: bytes, mime_type: str | None = None, language: str | None = None) -> str:
        return f"（收到 {len(audio)} bytes 音訊）"


class EchoTTS:
    name = "echo"

    async def synthesize(self, text: str, voice: str | None = None, fmt: str = "wav") -> bytes:
        # 回傳 0.5 秒靜音 WAV（fmt 目前忽略）
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 8000)
        return buf.getvalue()
