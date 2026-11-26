"""model-server 對 core 的 API 格式（OpenAI 風格子集，方便日後替換成雲端或其他相容服務）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)
    temperature: float | None = None
    max_tokens: int | None = None


class ChatChoice(BaseModel):
    index: int = 0
    message: ChatMessage
    finish_reason: str = "stop"


class ChatResponse(BaseModel):
    object: Literal["chat.completion"] = "chat.completion"
    model: str
    choices: list[ChatChoice]


class TranscriptionResponse(BaseModel):
    text: str


class SpeechRequest(BaseModel):
    input: str = Field(min_length=1)
    voice: str | None = None
    response_format: Literal["wav", "mp3", "opus"] = "wav"


class BackendInfo(BaseModel):
    llm: str
    stt: str
    tts: str
