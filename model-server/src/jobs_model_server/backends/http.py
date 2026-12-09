"""OpenAI 相容上游的共用 HTTP 用戶端（LLM / STT / TTS 的 openai_compat 後端共用）。

共通選項（route.options）：
- base_url：上游 API 根網址，通常以 `/v1` 結尾
  （llama-server `http://127.0.0.1:8080/v1`、Ollama `http://127.0.0.1:11434/v1`、
  vLLM `http://127.0.0.1:8000/v1`、DeepSeek `https://api.deepseek.com/v1`、
  RunPod pod `https://<pod-id>-8000.proxy.runpod.net/v1`、
  RunPod serverless `https://api.runpod.ai/v2/<endpoint-id>/openai/v1`）
- api_key：上游金鑰（建議寫成 `${DEEPSEEK_API_KEY}` 由環境變數提供）；空字串則不送 Authorization
- model：送往上游的模型名稱；不填則沿用請求中的 model
- timeout：秒數，預設 300（連線逾時固定 10 秒）
- headers：額外標頭
- verify_tls：預設 true；自簽憑證可設 false
- health_path：健康檢查路徑，預設 `models`（GET 回 2xx 即視為可用）；設為空字串則不探測
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from .base import BackendError


class UpstreamClient:
    def __init__(self, options: dict[str, Any], default_base_url: str | None = None):
        base_url = options.get("base_url") or default_base_url
        if not base_url:
            raise ValueError("openai_compat 後端需要 options.base_url")
        self.base_url = str(base_url).rstrip("/")
        self.model: str | None = options.get("model") or None
        self.health_path: str = options.get("health_path", "models")
        headers = {str(k): str(v) for k, v in (options.get("headers") or {}).items()}
        api_key = options.get("api_key")
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        timeout = float(options.get("timeout", 300))
        self.client = httpx.AsyncClient(
            base_url=self.base_url + "/",
            headers=headers,
            timeout=httpx.Timeout(timeout, connect=10.0),
            verify=bool(options.get("verify_tls", True)),
        )

    def upstream_model(self, requested: str | None) -> str | None:
        return self.model or requested

    async def check(self, resp: httpx.Response) -> None:
        """上游回非 2xx 時轉成 BackendError，並盡量保留上游的錯誤內容。"""
        if resp.is_success:
            return
        raw = await resp.aread()
        try:
            body: Any = json.loads(raw)
        except ValueError:
            body = None
        text = raw.decode("utf-8", "replace")[:2000]
        raise BackendError(f"上游 {resp.status_code}: {text}", status=resp.status_code, body=body, code="upstream_error")

    async def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            resp = await self.client.request(method, path, **kwargs)
        except httpx.HTTPError as e:
            raise BackendError(f"無法連線上游 {self.base_url}: {e!r}", status=503, code="upstream_unavailable") from e
        await self.check(resp)
        return resp

    async def open_stream(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """送出請求並在讀取主體前檢查狀態；呼叫端負責 `aclose()`。"""
        req = self.client.build_request(method, path, **kwargs)
        try:
            resp = await self.client.send(req, stream=True)
        except httpx.HTTPError as e:
            raise BackendError(f"無法連線上游 {self.base_url}: {e!r}", status=503, code="upstream_unavailable") from e
        if not resp.is_success:
            try:
                await self.check(resp)
            finally:
                await resp.aclose()
        return resp

    async def health(self) -> dict[str, Any]:
        info: dict[str, Any] = {"base_url": self.base_url}
        if not self.health_path:
            return {"ok": True, **info, "probe": "skipped"}
        try:
            resp = await self.client.get(self.health_path, timeout=5.0)
        except httpx.HTTPError as e:
            return {"ok": False, **info, "error": repr(e)}
        if resp.is_success:
            return {"ok": True, **info}
        return {"ok": False, **info, "error": f"HTTP {resp.status_code}"}

    async def aclose(self) -> None:
        await self.client.aclose()
