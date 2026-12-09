"""後端註冊表。匯入本套件即註冊所有內建後端。

新增後端：在對應模組（llm.py / stt.py / tts.py）或新模組中繼承
`LLMBackend` / `STTBackend` / `TTSBackend`，設定 `name`，加上 `@register`，
並確保該模組在此處被匯入。
"""

from . import llm, stt, tts  # noqa: F401 — 匯入以註冊
from .base import (
    Backend,
    BackendError,
    LLMBackend,
    SpeechRequest,
    SpeechResult,
    STTBackend,
    TranscriptionRequest,
    TTSBackend,
    available_backends,
    backend_class,
    register,
)

__all__ = [
    "Backend",
    "BackendError",
    "LLMBackend",
    "STTBackend",
    "TTSBackend",
    "SpeechRequest",
    "SpeechResult",
    "TranscriptionRequest",
    "available_backends",
    "backend_class",
    "register",
]
