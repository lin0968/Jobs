"""TTS 後端：openai_compat（轉發）、piper（呼叫 piper CLI）、mock（正弦波 WAV）。"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..audio import MEDIA_TYPES, sine_wav, wav_to_pcm
from .base import BackendError, SpeechRequest, SpeechResult, TTSBackend, register
from .http import UpstreamClient


def _wav_result(wav: bytes, fmt: str) -> SpeechResult:
    """本機後端只產生 WAV；要求 pcm 時取出原始 PCM，其他格式一律回 WAV（Content-Type 會標明）。"""
    if fmt == "pcm":
        return SpeechResult(wav_to_pcm(wav), MEDIA_TYPES["pcm"])
    return SpeechResult(wav, MEDIA_TYPES["wav"])


@register
class MockTTS(TTSBackend):
    """回傳一段短正弦波 WAV（不管輸入文字）。選項：duration（秒，預設 0.3）、frequency、sample_rate。"""

    name = "mock"

    async def synthesize(self, req: SpeechRequest) -> SpeechResult:
        wav = sine_wav(
            duration=float(self.options.get("duration", 0.3)),
            frequency=float(self.options.get("frequency", 440)),
            sample_rate=int(self.options.get("sample_rate", 22050)),
        )
        return _wav_result(wav, req.response_format)


@register
class OpenAICompatTTS(TTSBackend):
    """轉發到 OpenAI 相容的 `/audio/speech`（OpenAI、自架 openedai-speech / Kokoro-FastAPI…）。

    選項：見 http.py 的共通選項；另有 voice（覆寫請求的 voice）。
    """

    name = "openai_compat"

    def __init__(self, route: str, options: dict[str, Any]):
        super().__init__(route, options)
        self.up = UpstreamClient(options)

    async def synthesize(self, req: SpeechRequest) -> SpeechResult:
        body: dict[str, Any] = {
            "model": self.up.upstream_model(req.model),
            "input": req.input,
            "voice": self.options.get("voice") or req.voice,
            "response_format": req.response_format,
        }
        if req.speed is not None:
            body["speed"] = req.speed
        resp = await self.up.request("POST", "audio/speech", json=body)
        media = resp.headers.get("content-type") or MEDIA_TYPES.get(req.response_format, "application/octet-stream")
        return SpeechResult(resp.content, media)

    async def health(self) -> dict[str, Any]:
        return await self.up.health()

    async def aclose(self) -> None:
        await self.up.aclose()


@register
class PiperTTS(TTSBackend):
    """呼叫本機的 piper CLI（https://github.com/rhasspy/piper）：文字從 stdin 送入，輸出 WAV。

    選項：
    - executable：piper 執行檔（預設 `piper`，需在 PATH 中；也可給完整路徑）
    - model：預設語音模型 .onnx 路徑
    - voices：{voice 名稱: .onnx 路徑}，請求的 voice 命中時使用對應模型
    - speaker：多語者模型的 speaker id
    - extra_args：額外命令列參數
    - timeout：秒，預設 60
    """

    name = "piper"

    def _exe(self) -> str | None:
        exe = str(self.options.get("executable", "piper"))
        return shutil.which(exe) or (exe if Path(exe).is_file() else None)

    def _model_for(self, voice: str) -> str | None:
        voices = self.options.get("voices") or {}
        return voices.get(voice) or self.options.get("model")

    def _run(self, req: SpeechRequest) -> bytes:
        exe = self._exe()
        if not exe:
            raise BackendError("找不到 piper 執行檔（options.executable）", status=503, code="backend_unavailable")
        model = self._model_for(req.voice)
        if not model:
            raise BackendError("piper 需要 options.model 或 options.voices", status=500, code="backend_misconfigured")
        fd, out = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            cmd = [exe, "--model", str(model), "--output_file", out]
            if self.options.get("speaker") is not None:
                cmd += ["--speaker", str(self.options["speaker"])]
            if req.speed:
                cmd += ["--length_scale", f"{1.0 / req.speed:.3f}"]
            cmd += [str(a) for a in self.options.get("extra_args") or []]
            proc = subprocess.run(
                cmd,
                input=req.input.encode("utf-8"),
                capture_output=True,
                timeout=float(self.options.get("timeout", 60)),
            )
            if proc.returncode != 0:
                err = proc.stderr.decode("utf-8", "replace")[-1000:]
                raise BackendError(f"piper 失敗（{proc.returncode}）：{err}", status=500)
            return Path(out).read_bytes()
        except subprocess.TimeoutExpired as e:
            raise BackendError("piper 逾時", status=504) from e
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass

    async def synthesize(self, req: SpeechRequest) -> SpeechResult:
        if not req.input.strip():
            raise BackendError("input 不可為空", status=400, code="invalid_request")
        # 以執行緒呼叫 subprocess：Windows 上 uvicorn 的事件迴圈未必支援 asyncio 子程序
        wav = await asyncio.to_thread(self._run, req)
        return _wav_result(wav, req.response_format)

    async def health(self) -> dict[str, Any]:
        exe = self._exe()
        model = self.options.get("model")
        model_ok = bool(model and Path(model).is_file()) or bool(self.options.get("voices"))
        info: dict[str, Any] = {"ok": bool(exe) and model_ok, "executable": exe, "model": model}
        if not exe:
            info["error"] = "找不到 piper 執行檔"
        elif not model_ok:
            info["error"] = "找不到語音模型"
        return info
