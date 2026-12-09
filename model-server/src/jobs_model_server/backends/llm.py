"""LLM 後端：openai_compat（轉發）、echo（測試/開發用模擬）。"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from .base import BackendError, LLMBackend, register
from .http import UpstreamClient


@register
class OpenAICompatLLM(LLMBackend):
    """轉發到任何 OpenAI 相容的 `/chat/completions`：vLLM、llama-server、Ollama /v1、
    DeepSeek、OpenAI、RunPod…。請求主體原樣轉發（含 tools / tool_choice），只替換 model；
    回應原樣傳回（含 tool_calls）。

    額外選項（除 http.py 的共通選項外）：
    - extra_body：合併進每個請求主體的欄位（請求本身已有的欄位優先），
      例如 llama-server 關閉思考 `{chat_template_kwargs: {enable_thinking: false}}`
    """

    name = "openai_compat"

    def __init__(self, route: str, options: dict[str, Any]):
        super().__init__(route, options)
        self.up = UpstreamClient(options)
        self.extra_body: dict[str, Any] = dict(options.get("extra_body") or {})

    def _body(self, body: dict[str, Any], stream: bool) -> dict[str, Any]:
        out = {**self.extra_body, **body}
        model = self.up.upstream_model(body.get("model"))
        if model:
            out["model"] = model
        out["stream"] = stream
        return out

    async def chat(self, body: dict[str, Any]) -> dict[str, Any]:
        resp = await self.up.request("POST", "chat/completions", json=self._body(body, False))
        try:
            return resp.json()
        except ValueError as e:
            raise BackendError(f"上游回傳非 JSON：{resp.text[:500]}") from e

    async def chat_stream(self, body: dict[str, Any]) -> AsyncIterator[bytes]:
        resp = await self.up.open_stream("POST", "chat/completions", json=self._body(body, True))

        async def gen() -> AsyncIterator[bytes]:
            try:
                async for chunk in resp.aiter_raw():
                    yield chunk
            finally:
                await resp.aclose()

        return gen()

    async def health(self) -> dict[str, Any]:
        return {**await self.up.health(), "model": self.up.model}

    async def aclose(self) -> None:
        await self.up.aclose()


def _text_of(content: Any) -> str:
    """OpenAI message content 可能是字串或 parts 陣列；取出文字部分。"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return str(content)


def _sse(obj: Any) -> bytes:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode()


@register
class EchoLLM(LLMBackend):
    """確定性的模擬 LLM（不需任何模型），給開發與 agent 整合測試用。

    規則（依最後一則訊息）：
    - 最後一則是 `tool`：回覆 `工具結果：<content>`（避免 agent 工具迴圈無限重複）
    - 最後一則 user 訊息為 `/tool <name> <json>` 且請求的 tools 中有 `<name>`：回傳 tool_call
    - 其他：回覆 `prefix + 最後一則 user 訊息`

    選項：prefix（預設空字串）、chunk_size（串流每塊字數，預設 4）
    """

    name = "echo"

    def __init__(self, route: str, options: dict[str, Any]):
        super().__init__(route, options)
        self.prefix: str = str(options.get("prefix", ""))
        self.chunk_size = max(1, int(options.get("chunk_size", 4)))

    def _decide(self, body: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
        messages = body.get("messages") or []
        if not messages:
            raise BackendError("messages 不可為空", status=400, code="invalid_request")
        last = messages[-1]
        if last.get("role") == "tool":
            return f"工具結果：{_text_of(last.get('content'))}", None
        user_text = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                user_text = _text_of(m.get("content"))
                break
        tools = body.get("tools") or []
        if tools and body.get("tool_choice") != "none" and user_text.startswith("/tool "):
            parts = user_text[len("/tool ") :].strip().split(None, 1)
            name = parts[0] if parts else ""
            args_text = parts[1] if len(parts) > 1 else "{}"
            names = {t.get("function", {}).get("name") for t in tools if isinstance(t, dict)}
            if name in names:
                try:
                    args = json.dumps(json.loads(args_text), ensure_ascii=False)
                except ValueError:
                    return f"/tool 參數不是合法 JSON：{args_text}", None
                call = {
                    "id": f"call_{uuid.uuid4().hex[:12]}",
                    "type": "function",
                    "function": {"name": name, "arguments": args},
                }
                return None, call
            return f"找不到工具：{name}", None
        return self.prefix + user_text, None

    @staticmethod
    def _usage(body: dict[str, Any], completion: str) -> dict[str, int]:
        prompt = sum(len(_text_of(m.get("content"))) for m in body.get("messages") or [])
        return {"prompt_tokens": prompt, "completion_tokens": len(completion), "total_tokens": prompt + len(completion)}

    async def chat(self, body: dict[str, Any]) -> dict[str, Any]:
        text, call = self._decide(body)
        message: dict[str, Any] = {"role": "assistant", "content": text}
        if call:
            message["tool_calls"] = [call]
        return {
            "id": f"chatcmpl-echo-{uuid.uuid4().hex[:12]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.get("model") or "echo",
            "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if call else "stop"}],
            "usage": self._usage(body, text or json.dumps(call)),
        }

    async def chat_stream(self, body: dict[str, Any]) -> AsyncIterator[bytes]:
        text, call = self._decide(body)
        cid = f"chatcmpl-echo-{uuid.uuid4().hex[:12]}"
        created = int(time.time())
        model = body.get("model") or "echo"

        def chunk(delta: dict[str, Any], finish: str | None = None) -> bytes:
            return _sse(
                {
                    "id": cid,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                }
            )

        async def gen() -> AsyncIterator[bytes]:
            yield chunk({"role": "assistant", "content": ""})
            if call:
                yield chunk({"tool_calls": [{"index": 0, **call}]})
                yield chunk({}, "tool_calls")
            else:
                assert text is not None
                for i in range(0, len(text), self.chunk_size):
                    yield chunk({"content": text[i : i + self.chunk_size]})
                yield chunk({}, "stop")
            yield b"data: [DONE]\n\n"

        return gen()
