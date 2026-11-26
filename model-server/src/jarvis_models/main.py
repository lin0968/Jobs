"""model-server 進入點（預設 http://127.0.0.1:8001）。

API（OpenAI 風格子集）：
    GET  /health
    POST /v1/chat/completions
    POST /v1/audio/transcriptions   (multipart: file)
    POST /v1/audio/speech           → audio bytes
"""

from __future__ import annotations

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import Response

from .backends.registry import make_llm, make_stt, make_tts
from .config import Settings, get_settings
from .schemas import (
    BackendInfo,
    ChatChoice,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    SpeechRequest,
    TranscriptionResponse,
)

MIME = {"wav": "audio/wav", "mp3": "audio/mpeg", "opus": "audio/ogg"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="假維斯 model-server", version="0.1.0")
    app.state.llm = make_llm(settings.llm_backend)
    app.state.stt = make_stt(settings.stt_backend)
    app.state.tts = make_tts(settings.tts_backend)

    @app.get("/health", response_model=BackendInfo)
    async def health(request: Request) -> BackendInfo:
        s = request.app.state
        return BackendInfo(llm=s.llm.name, stt=s.stt.name, tts=s.tts.name)

    @app.post("/v1/chat/completions", response_model=ChatResponse)
    async def chat(req: ChatRequest, request: Request) -> ChatResponse:
        llm = request.app.state.llm
        text = await llm.chat(req.messages, temperature=req.temperature, max_tokens=req.max_tokens)
        return ChatResponse(
            model=req.model or llm.name,
            choices=[ChatChoice(message=ChatMessage(role="assistant", content=text))],
        )

    @app.post("/v1/audio/transcriptions", response_model=TranscriptionResponse)
    async def transcribe(
        request: Request, file: UploadFile = File(...), language: str | None = Form(None)
    ) -> TranscriptionResponse:
        audio = await file.read()
        text = await request.app.state.stt.transcribe(audio, file.content_type, language)
        return TranscriptionResponse(text=text)

    @app.post("/v1/audio/speech")
    async def speech(req: SpeechRequest, request: Request) -> Response:
        audio = await request.app.state.tts.synthesize(req.input, req.voice, req.response_format)
        return Response(content=audio, media_type=MIME[req.response_format])

    return app


app = create_app()


def run() -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run("jarvis_models.main:app", host=s.host, port=s.port)


if __name__ == "__main__":
    run()
