"""FastAPI 應用：OpenAI 相容端點 + /health + /v1/system/hardware。"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse

from . import __version__, hardware
from .backends import BackendError, LLMBackend, SpeechRequest, STTBackend, TranscriptionRequest, TTSBackend
from .config import Settings, load_settings
from .router import Router

log = logging.getLogger(__name__)


def _error(status: int, message: str, code: str = "error", type_: str | None = None) -> JSONResponse:
    """OpenAI 風格的錯誤主體。"""
    return JSONResponse(
        status_code=status,
        content={"error": {"message": message, "type": type_ or ("invalid_request_error" if status < 500 else "server_error"), "code": code}},
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    router = Router(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await router.start()
        try:
            yield
        finally:
            await router.aclose()

    app = FastAPI(title="Ssun JOBS model-server", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.router = router

    if settings.server.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.server.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # ---------- 錯誤處理 ----------

    @app.exception_handler(BackendError)
    async def _backend_error(_req: Request, exc: BackendError) -> JSONResponse:
        if isinstance(exc.body, dict) and "error" in exc.body:
            return JSONResponse(status_code=exc.status, content=exc.body)  # 上游錯誤原樣透傳
        return _error(exc.status, exc.message, exc.code)

    @app.exception_handler(HTTPException)
    async def _http_error(_req: Request, exc: HTTPException) -> JSONResponse:
        resp = _error(exc.status_code, str(exc.detail), "http_error")
        if exc.headers:
            resp.headers.update(exc.headers)
        return resp

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(400, f"請求格式錯誤：{exc.errors()}", "invalid_request")

    # ---------- 驗證 ----------

    keys = [k for k in settings.auth.api_keys if k]

    async def require_auth(request: Request) -> None:
        if not keys:
            return
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not any(secrets.compare_digest(token.strip(), k) for k in keys):
            raise HTTPException(401, "缺少或錯誤的 API 金鑰（Authorization: Bearer <key>）", headers={"WWW-Authenticate": "Bearer"})

    auth = [Depends(require_auth)]

    # ---------- 端點 ----------

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {**await router.health(), "version": __version__}

    @app.get("/v1/models", dependencies=auth)
    async def list_models() -> dict[str, Any]:
        return {"object": "list", "data": router.model_list()}

    @app.post("/v1/chat/completions", dependencies=auth)
    async def chat_completions(request: Request) -> Response:
        try:
            body = await request.json()
        except ValueError:
            return _error(400, "主體必須是 JSON", "invalid_request")
        if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            return _error(400, "缺少 messages 陣列", "invalid_request")
        route = router.resolve("llm", body.get("model"))
        backend = route.backend
        assert isinstance(backend, LLMBackend)
        if body.get("stream"):
            stream = await backend.chat_stream(body)
            return StreamingResponse(
                stream,
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Jobs-Route": route.name},
            )
        result = await backend.chat(body)
        return JSONResponse(result, headers={"X-Jobs-Route": route.name})

    @app.post("/v1/audio/transcriptions", dependencies=auth)
    async def transcriptions(
        file: UploadFile = File(...),
        model: str = Form(""),
        language: str | None = Form(None),
        prompt: str | None = Form(None),
        response_format: str = Form("json"),
        temperature: float | None = Form(None),
    ) -> Response:
        audio = await file.read()
        route = router.resolve("stt", model or None)
        backend = route.backend
        assert isinstance(backend, STTBackend)
        text = await backend.transcribe(
            TranscriptionRequest(
                audio=audio,
                filename=file.filename or "audio.wav",
                content_type=file.content_type,
                model=model,
                language=language or None,
                prompt=prompt,
                temperature=temperature,
            )
        )
        if response_format == "text":
            return PlainTextResponse(text)
        return JSONResponse({"text": text}, headers={"X-Jobs-Route": route.name})

    @app.post("/v1/audio/speech", dependencies=auth)
    async def speech(request: Request) -> Response:
        try:
            body = await request.json()
        except ValueError:
            return _error(400, "主體必須是 JSON", "invalid_request")
        text = body.get("input") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text:
            return _error(400, "缺少 input 文字", "invalid_request")
        route = router.resolve("tts", body.get("model"))
        backend = route.backend
        assert isinstance(backend, TTSBackend)
        speed = body.get("speed")
        result = await backend.synthesize(
            SpeechRequest(
                input=text,
                model=str(body.get("model") or ""),
                voice=str(body.get("voice") or "default"),
                response_format=str(body.get("response_format") or "wav"),
                speed=float(speed) if speed is not None else None,
            )
        )
        return Response(result.audio, media_type=result.media_type, headers={"X-Jobs-Route": route.name})

    @app.get("/v1/system/hardware", dependencies=auth)
    async def system_hardware() -> dict[str, Any]:
        if not hasattr(app.state, "hardware"):
            app.state.hardware = await asyncio.to_thread(hardware.detect)
        return {**app.state.hardware, "active_config": settings.source}

    return app
