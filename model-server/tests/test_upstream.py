"""openai_compat 後端：以 respx 模擬上游，確認請求/回應原樣透傳。"""

from __future__ import annotations

import copy
import json

import httpx
import respx

from jobs_model_server.config import DEV_MOCK

from .conftest import make_client

BASE = "http://upstream.test/v1"

TOOLS = [
    {
        "type": "function",
        "function": {"name": "set_alarm", "parameters": {"type": "object", "properties": {"time": {"type": "string"}}}},
    }
]

UPSTREAM_RESPONSE = {
    "id": "chatcmpl-up-1",
    "object": "chat.completion",
    "created": 1,
    "model": "real-model",
    "choices": [
        {
            "index": 0,
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": "call_abc", "type": "function", "function": {"name": "set_alarm", "arguments": '{"time":"07:00"}'}}
                ],
            },
            "finish_reason": "tool_calls",
        }
    ],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
}


def _config() -> dict:
    data = copy.deepcopy(DEV_MOCK)
    data["llm"] = {
        "default": "up",
        "routes": {
            "up": {
                "backend": "openai_compat",
                "models": ["alias-model"],
                "options": {
                    "base_url": BASE,
                    "api_key": "sk-test",
                    "model": "real-model",
                    "extra_body": {"temperature": 0.1, "chat_template_kwargs": {"enable_thinking": False}},
                },
            },
            "echo": {"backend": "echo", "models": ["echo"]},
        },
    }
    data["stt"]["routes"]["up"] = {"backend": "openai_compat", "models": ["up-stt"], "options": {"base_url": BASE}}
    data["tts"]["routes"]["up"] = {"backend": "openai_compat", "models": ["up-tts"], "options": {"base_url": BASE}}
    return data


@respx.mock
def test_tool_call_passthrough() -> None:
    route = respx.post(f"{BASE}/chat/completions").mock(return_value=httpx.Response(200, json=UPSTREAM_RESPONSE))
    req = {
        "model": "alias-model",
        "messages": [{"role": "user", "content": "七點叫我"}],
        "tools": TOOLS,
        "tool_choice": "auto",
        "temperature": 0.5,
    }
    with make_client(_config()) as c:
        r = c.post("/v1/chat/completions", json=req)
    assert r.status_code == 200
    assert r.json() == UPSTREAM_RESPONSE  # tool_calls 原樣回傳

    sent = json.loads(route.calls.last.request.content)
    assert route.calls.last.request.headers["authorization"] == "Bearer sk-test"
    assert sent["model"] == "real-model"  # 換成上游模型名
    assert sent["tools"] == TOOLS and sent["tool_choice"] == "auto"
    assert sent["temperature"] == 0.5  # 請求欄位優先於 extra_body
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}
    assert sent["stream"] is False


@respx.mock
def test_stream_passthrough() -> None:
    sse = (
        b'data: {"choices":[{"index":0,"delta":{"role":"assistant","content":""}}]}\n\n'
        b'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"call_1","type":"function",'
        b'"function":{"name":"set_alarm","arguments":"{}"}}]}}]}\n\n'
        b"data: [DONE]\n\n"
    )
    route = respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})
    )
    with make_client(_config()) as c:
        with c.stream(
            "POST",
            "/v1/chat/completions",
            json={"model": "anything", "stream": True, "messages": [{"role": "user", "content": "x"}], "tools": TOOLS},
        ) as r:
            assert r.status_code == 200
            body = r.read()
    assert body == sse
    assert json.loads(route.calls.last.request.content)["stream"] is True


@respx.mock
def test_upstream_error_passthrough() -> None:
    err = {"error": {"message": "Invalid API key", "type": "authentication_error", "code": "invalid_api_key"}}
    respx.post(f"{BASE}/chat/completions").mock(return_value=httpx.Response(401, json=err))
    with make_client(_config()) as c:
        r = c.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "x"}]})
        assert r.status_code == 401
        assert r.json() == err
        r = c.post("/v1/chat/completions", json={"stream": True, "messages": [{"role": "user", "content": "x"}]})
        assert r.status_code == 401


def test_upstream_unreachable() -> None:
    data = _config()
    data["llm"]["routes"]["up"]["options"]["base_url"] = "http://127.0.0.1:9/v1"
    with make_client(data) as c:
        r = c.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "x"}]})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "upstream_unavailable"


@respx.mock
def test_model_routing_to_echo_alongside_upstream() -> None:
    with make_client(_config()) as c:
        r = c.post("/v1/chat/completions", json={"model": "echo", "messages": [{"role": "user", "content": "hi"}]})
    assert r.json()["choices"][0]["message"]["content"] == "hi"


@respx.mock
def test_stt_and_tts_forwarding() -> None:
    stt = respx.post(f"{BASE}/audio/transcriptions").mock(return_value=httpx.Response(200, json={"text": "上游文字"}))
    tts = respx.post(f"{BASE}/audio/speech").mock(
        return_value=httpx.Response(200, content=b"ID3fake-mp3", headers={"content-type": "audio/mpeg"})
    )
    with make_client(_config()) as c:
        r = c.post(
            "/v1/audio/transcriptions",
            files={"file": ("a.wav", b"RIFFdata", "audio/wav")},
            data={"model": "up-stt", "language": "zh"},
        )
        assert r.json() == {"text": "上游文字"}
        content = stt.calls.last.request.content
        assert b"RIFFdata" in content and b'name="language"' in content

        r = c.post("/v1/audio/speech", json={"model": "up-tts", "input": "你好", "voice": "alloy", "response_format": "mp3"})
        assert r.content == b"ID3fake-mp3"
        assert r.headers["content-type"] == "audio/mpeg"
        assert json.loads(tts.calls.last.request.content)["voice"] == "alloy"
