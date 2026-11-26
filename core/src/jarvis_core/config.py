from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

CORE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """core 設定，可由環境變數（JARVIS_ 前綴）或 core/.env 覆寫。"""

    model_config = SettingsConfigDict(env_prefix="JARVIS_", env_file=CORE_DIR / ".env", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8000

    face_dist: Path = Path("../face-app/dist")
    body_dist: Path = Path("../body-app/dist")

    ssl_certfile: Path | None = None
    ssl_keyfile: Path | None = None

    def resolve(self, p: Path) -> Path:
        return p if p.is_absolute() else (CORE_DIR / p).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
