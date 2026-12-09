from __future__ import annotations

import copy
import io
import json
import wave

from fastapi.testclient import TestClient

from jobs_model_server.config import DEV_MOCK

from .conftest import make_client

WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "查天氣",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
    },
}


def sse_events(text: str) -> list[str]:
    return [line[len("data: ") :] for line in text.splitlines() if line.startswith("data: ")]


def test_models_list(client: TestClient) -> None:
    r = client.get("/v1/models")
    assert r.status_code == 200
    body = r.json()
    assert body["object"] == "list"
    ids = {(m["kind"], m["id"]) for m in body["data"]}
    assert ("llm", "echo") in ids
    assert ("stt", "whisper-1") in ids
    assert ("tts", "tts-1") in ids
    assert all(m["object"] == "model" for m in body["data"])


def test_chat_non_stream_echo(client: TestClient) -> None:
    r = client.post(
        "/v1/chat/completions",
        json={"model": "echo", "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "哈囉"}]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"] == {"role": "assistant", "content": "哈囉"}
    assert body["choices"][0]["finish_reason"] == "stop"
    assert r.headers["x-jobs-route"] == "echo"


def test_chat_unknown_model_uses_default_route(client: TestClient) -> None:
    r = client.post("/v1/chat/completions", json={"model": "gpt-999", "messages": [{"role": "user", "content": "x"}]})
    assert r.status_code == 200
    assert r.headers["x-jobs-route"] == "echo"


def test_chat_stream_echo(client: TestClient) -> None:
    with client.stream(
        "POST",
        "/v1/chat/completions",
        json={"model": "echo", "stream": True, "messages": [{"role": "user", "content": "你好世界，這是串流"}]},
    ) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        text = r.read().decode()
    events = sse_events(text)
    assert events[-1] == "[DONE]"
    chunks = [json.loads(e) for e in events[:-1]]
    content = "".join(c["choices"][0]["delta"].get("content") or "" for c in chunks)
    assert content == "你好世界，這是串流"
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)


def test_echo_tool_call_and_tool_result(client: TestClient) -> None:
    msgs = [{"role": "user", "content": '/tool get_weather {"city": "台北"}'}]
    r = client.post("/v1/chat/completions", json={"model": "echo", "messages": msgs, "tools": [WEATHER_TOOL]})
    choice = r.json()["choices"][0]
    assert choice["finish_reason"] == "tool_calls"
    call = choice["message"]["tool_calls"][0]
    assert call["type"] == "function"
    assert call["function"]["name"] == "get_weather"
    assert json.loads(call["function"]["arguments"]) == {"city": "台北"}

    # 帶回工具結果 → echo 回覆文字，不再呼叫工具
    msgs += [
        {"role": "assistant", "content": None, "tool_calls": [call]},
        {"role": "tool", "tool_call_id": call["id"], "content": "晴 25 度"},
    ]
    r = client.post("/v1/chat/completions", json={"model": "echo", "messages": msgs, "tools": [WEATHER_TOOL]})
    choice = r.json()["choices"][0]
    assert choice["finish_reason"] == "stop"
    assert choice["message"]["content"] == "工具結果：晴 25 度"


def test_echo_tool_call_stream(client: TestClient) -> None:
    with client.stream(
        "POST",
        "/v1/chat/completions",
        json={
            "model": "echo",
            "stream": True,
            "tools": [WEATHER_TOOL],
            "messages": [{"role": "user", "content": '/tool get_weather {"city":"高雄"}'}],
        },
    ) as r:
        events = sse_events(r.read().decode())
    chunks = [json.loads(e) for e in events[:-1]]
    calls = [c["choices"][0]["delta"]["tool_calls"] for c in chunks if "tool_calls" in c["choices"][0]["delta"]]
    assert calls[0][0]["function"]["name"] == "get_weather"
    assert calls[0][0]["index"] == 0
    assert chunks[-1]["choices"][0]["finish_reason"] == "tool_calls"


def test_echo_without_tools_does_not_call(client: TestClient) -> None:
    r = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "/tool x {}"}]})
    assert "tool_calls" not in r.json()["choices"][0]["message"]


def test_chat_bad_request(client: TestClient) -> None:
    r = client.post("/v1/chat/completions", json={"model": "echo"})
    assert r.status_code == 400
    assert "error" in r.json()


def test_transcription_mock(client: TestClient) -> None:
    r = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", b"RIFF....fake", "audio/wav")},
        data={"model": "whisper-1", "language": "zh"},
    )
    assert r.status_code == 200
    assert r.json() == {"text": DEV_MOCK["stt"]["routes"]["mock"]["options"]["text"]}


def test_transcription_text_format(client: TestClient) -> None:
    r = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", b"xx", "audio/wav")},
        data={"model": "whisper-1", "response_format": "text"},
    )
    assert r.status_code == 200
    assert r.text.startswith("你好")


def test_transcription_requires_file(client: TestClient) -> None:
    r = client.post("/v1/audio/transcriptions", data={"model": "whisper-1"})
    assert r.status_code == 400


def test_speech_mock_returns_wav(client: TestClient) -> None:
    r = client.post("/v1/audio/speech", json={"model": "tts-1", "input": "你好", "voice": "alloy", "response_format": "wav"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.content[:4] == b"RIFF" and r.content[8:12] == b"WAVE"
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getnchannels() == 1
        assert abs(w.getnframes() / w.getframerate() - 0.3) < 0.01


def test_speech_pcm_and_validation(client: TestClient) -> None:
    r = client.post("/v1/audio/speech", json={"model": "tts-1", "input": "x", "response_format": "pcm"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/L16"
    assert r.content[:4] != b"RIFF"
    assert client.post("/v1/audio/speech", json={"model": "tts-1"}).status_code == 400


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    for kind, backend in (("llm", "echo"), ("stt", "mock"), ("tts", "mock")):
        assert body[kind]["ok"] is True
        assert body[kind]["backend"] == backend
        assert body[kind]["default"] in body[kind]["routes"]


def test_health_reports_down_upstream() -> None:
    data = copy.deepcopy(DEV_MOCK)
    data["llm"] = {
        "routes": {"dead": {"backend": "openai_compat", "options": {"base_url": "http://127.0.0.1:9/v1"}}},
    }
    with make_client(data) as c:
        body = c.get("/health").json()
    assert body["ok"] is False
    assert body["llm"]["ok"] is False
    assert body["stt"]["ok"] is True


def test_hardware_endpoint(client: TestClient) -> None:
    r = client.get("/v1/system/hardware")
    assert r.status_code == 200
    body = r.json()
    for key in ("os", "arch", "cpu_count", "ram_gb", "gpus", "apple_silicon", "engines", "recommendation"):
        assert key in body
    assert body["recommendation"]["profile"]
    assert body["active_config"] == "inline"


def test_auth() -> None:
    data = copy.deepcopy(DEV_MOCK)
    data["auth"] = {"api_keys": ["secret-1", "secret-2"]}
    with make_client(data) as c:
        assert c.get("/health").status_code == 200  # /health 不需驗證
        r = c.get("/v1/models")
        assert r.status_code == 401
        assert r.json()["error"]["message"]
        assert r.headers["www-authenticate"] == "Bearer"
        assert c.get("/v1/models", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/v1/models", headers={"Authorization": "Bearer secret-2"}).status_code == 200
        r = c.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer secret-1"},
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
        assert r.status_code == 200
        assert c.post("/v1/audio/speech", json={"input": "x"}).status_code == 401
