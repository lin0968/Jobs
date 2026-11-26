from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

SERVER_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JARVIS_MODEL_", env_file=SERVER_DIR / ".env", extra="ignore")

    host: str = "127.0.0.1"  # 只給 core 呼叫，預設不對外
    port: int = 8001

    llm_backend: str = "echo"
    stt_backend: str = "echo"
    tts_backend: str = "echo"


@lru_cache
def get_settings() -> Settings:
    return Settings()
