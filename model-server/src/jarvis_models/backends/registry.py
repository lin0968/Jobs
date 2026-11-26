"""後端註冊表：設定檔中的名稱 → 後端類別。"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from .base import LLMBackend, STTBackend, TTSBackend
from .echo import EchoLLM, EchoSTT, EchoTTS

LLM_BACKENDS: dict[str, Callable[[], LLMBackend]] = {"echo": EchoLLM}
STT_BACKENDS: dict[str, Callable[[], STTBackend]] = {"echo": EchoSTT}
TTS_BACKENDS: dict[str, Callable[[], TTSBackend]] = {"echo": EchoTTS}

T = TypeVar("T")


def _make(table: dict[str, Callable[[], T]], name: str, kind: str) -> T:
    if name not in table:
        raise ValueError(f"未知的 {kind} 後端：{name}（可用：{', '.join(table)}）")
    return table[name]()


def make_llm(name: str) -> LLMBackend:
    return _make(LLM_BACKENDS, name, "LLM")


def make_stt(name: str) -> STTBackend:
    return _make(STT_BACKENDS, name, "STT")


def make_tts(name: str) -> TTSBackend:
    return _make(TTS_BACKENDS, name, "TTS")
