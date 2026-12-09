"""STT 後端：faster_whisper（本機）、openai_compat（轉發）、mock（固定文字）。"""

from __future__ import annotations

import asyncio
import importlib.util
import io
import logging
import threading
from typing import Any

from .base import BackendError, STTBackend, TranscriptionRequest, register
from .http import UpstreamClient

log = logging.getLogger(__name__)

# 前身專案實測：給繁體中文提示句，whisper 會直接輸出繁體，避免出現簡體字
DEFAULT_ZH_PROMPT = "以下是繁體中文的句子。"


@register
class MockSTT(STTBackend):
    """回傳固定文字。選項：text。"""

    name = "mock"

    async def transcribe(self, req: TranscriptionRequest) -> str:
        if not req.audio:
            raise BackendError("音檔是空的", status=400, code="invalid_request")
        return str(self.options.get("text", "你好，這是模擬的語音辨識結果。"))


@register
class OpenAICompatSTT(STTBackend):
    """轉發到 OpenAI 相容的 `/audio/transcriptions`（OpenAI、Groq、whisper.cpp server 的
    OpenAI 相容端點、RunPod 上的 faster-whisper-server/speaches…）。

    選項：見 http.py 的共通選項；另有 default_prompt（請求沒帶 prompt 時使用）。
    """

    name = "openai_compat"

    def __init__(self, route: str, options: dict[str, Any]):
        super().__init__(route, options)
        self.up = UpstreamClient(options)
        self.default_prompt: str | None = options.get("default_prompt")

    async def transcribe(self, req: TranscriptionRequest) -> str:
        data: dict[str, str] = {"response_format": "json"}
        model = self.up.upstream_model(req.model)
        if model:
            data["model"] = model
        if req.language:
            data["language"] = req.language
        prompt = req.prompt or self.default_prompt
        if prompt:
            data["prompt"] = prompt
        if req.temperature is not None:
            data["temperature"] = str(req.temperature)
        files = {"file": (req.filename, req.audio, req.content_type or "application/octet-stream")}
        resp = await self.up.request("POST", "audio/transcriptions", data=data, files=files)
        try:
            return str(resp.json().get("text", ""))
        except ValueError:
            return resp.text

    async def health(self) -> dict[str, Any]:
        return await self.up.health()

    async def aclose(self) -> None:
        await self.up.aclose()


@register
class FasterWhisperSTT(STTBackend):
    """本機 faster-whisper（`pip install -e ".[stt-local]"`）。第一次請求時才載入模型。

    選項：
    - model_size：tiny / base / small / medium / large-v3 / 或本機模型資料夾路徑（預設 small）
    - device：auto / cpu / cuda（預設 auto）
    - compute_type：default / int8 / int8_float16 / float16（預設 default）
    - download_root：模型下載位置（預設 HuggingFace 快取）
    - cpu_threads：CPU 執行緒數（預設 0 = 自動）
    - beam_size：預設 5
    - vad_filter：預設 true（去除靜音段）
    - language：請求沒帶 language 時的預設值（例如 zh）
    - initial_prompt：請求沒帶 prompt 時的提示句（預設為繁體中文提示句；設為空字串則不使用）
    - preload：true 時服務啟動後立即在背景載入模型
    """

    name = "faster_whisper"

    def __init__(self, route: str, options: dict[str, Any]):
        super().__init__(route, options)
        self._model: Any = None
        self._lock = threading.Lock()
        self._error: str | None = None
        if options.get("preload"):
            threading.Thread(target=self._safe_load, daemon=True).start()

    @staticmethod
    def installed() -> bool:
        return importlib.util.find_spec("faster_whisper") is not None

    def _safe_load(self) -> None:
        try:
            self._load()
        except Exception:  # noqa: BLE001 — 背景預載失敗只記錄，請求時會再報錯
            log.exception("faster-whisper 預載失敗")

    def _load(self) -> Any:
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from faster_whisper import WhisperModel  # 延遲匯入：沒裝也能啟動服務
            except ImportError as e:
                self._error = "未安裝 faster-whisper：pip install -e \".[stt-local]\""
                raise BackendError(self._error, status=503, code="backend_unavailable") from e
            o = self.options
            log.info("載入 faster-whisper 模型 %s …", o.get("model_size", "small"))
            try:
                self._model = WhisperModel(
                    o.get("model_size", "small"),
                    device=o.get("device", "auto"),
                    compute_type=o.get("compute_type", "default"),
                    download_root=o.get("download_root"),
                    cpu_threads=int(o.get("cpu_threads", 0)),
                )
            except Exception as e:  # noqa: BLE001
                self._error = f"faster-whisper 模型載入失敗：{e!r}"
                raise BackendError(self._error, status=503, code="backend_unavailable") from e
            self._error = None
            return self._model

    def _run(self, req: TranscriptionRequest) -> str:
        model = self._load()
        prompt = req.prompt if req.prompt is not None else self.options.get("initial_prompt", DEFAULT_ZH_PROMPT)
        segments, _info = model.transcribe(
            io.BytesIO(req.audio),
            language=req.language or self.options.get("language"),
            initial_prompt=prompt or None,
            beam_size=int(self.options.get("beam_size", 5)),
            vad_filter=bool(self.options.get("vad_filter", True)),
            temperature=req.temperature if req.temperature is not None else 0.0,
        )
        return "".join(s.text for s in segments).strip()

    async def transcribe(self, req: TranscriptionRequest) -> str:
        if not req.audio:
            raise BackendError("音檔是空的", status=400, code="invalid_request")
        return await asyncio.to_thread(self._run, req)

    async def health(self) -> dict[str, Any]:
        info: dict[str, Any] = {"installed": self.installed(), "loaded": self._model is not None}
        if self._error:
            info["error"] = self._error
        info["ok"] = info["installed"] and not self._error
        return info
