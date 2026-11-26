"""hardware 服務進入點（預設 http://127.0.0.1:8002，只給 core 呼叫）。

API：
    GET  /health
    POST /commands   body: HardwareCommand（見 protocol/src/jarvis_protocol/hardware.py）
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

from fastapi import Body, FastAPI, Request
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

from jarvis_protocol import HardwareCommand

from .drivers import make_driver

HW_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JARVIS_HW_", env_file=HW_DIR / ".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8002
    driver: str = "mock"


@lru_cache
def get_settings() -> Settings:
    return Settings()


class Health(BaseModel):
    status: str = "ok"
    driver: str


class Ack(BaseModel):
    ok: bool = True


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await app.state.driver.close()

    app = FastAPI(title="假維斯 hardware", version="0.1.0", lifespan=lifespan)
    app.state.driver = make_driver(settings.driver)

    @app.get("/health", response_model=Health)
    async def health(request: Request) -> Health:
        return Health(driver=request.app.state.driver.name)

    @app.post("/commands", response_model=Ack)
    async def command(request: Request, cmd: HardwareCommand = Body(...)) -> Ack:
        await request.app.state.driver.execute(cmd)
        return Ack()

    return app


app = create_app()


def run() -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run("jarvis_hardware.main:app", host=s.host, port=s.port)


if __name__ == "__main__":
    run()
