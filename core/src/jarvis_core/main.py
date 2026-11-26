"""FastAPI 應用程式進入點。

開發啟動（在 core/ 目錄下）：
    uvicorn jarvis_core.main:app --reload --host 0.0.0.0 --port 8000
或：
    jarvis-core
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import api, ws
from .brain import Brain
from .config import Settings, get_settings
from .hub import ConnectionHub
from .model_client import EchoModelClient, ModelClient
from .state import StateManager

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, model: ModelClient | None = None) -> FastAPI:
    settings = settings or get_settings()

    app = FastAPI(title="假維斯 core", version="0.1.0")

    state = StateManager()
    hub = ConnectionHub()
    state.subscribe(hub.broadcast_state)

    app.state.settings = settings
    app.state.state = state
    app.state.hub = hub
    app.state.brain = Brain(state, model or EchoModelClient())

    app.include_router(api.router)
    app.include_router(ws.router)

    # 托管前端打包結果（存在時才掛載）
    for mount, dist in (("/face", settings.face_dist), ("/body", settings.body_dist)):
        path = settings.resolve(dist)
        if path.is_dir():
            app.mount(mount, StaticFiles(directory=path, html=True), name=mount.strip("/"))
            log.info("serving %s from %s", mount, path)

    return app


app = create_app()


def run() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    uvicorn.run(
        "jarvis_core.main:app",
        host=s.host,
        port=s.port,
        ssl_certfile=str(s.resolve(s.ssl_certfile)) if s.ssl_certfile else None,
        ssl_keyfile=str(s.resolve(s.ssl_keyfile)) if s.ssl_keyfile else None,
    )


if __name__ == "__main__":
    run()
