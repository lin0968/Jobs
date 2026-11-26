from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from jarvis_core.config import Settings
from jarvis_core.main import create_app
from jarvis_protocol import parse_server_message


@pytest.fixture
def client() -> TestClient:
    app = create_app(Settings(face_dist="__none__", body_dist="__none__"))
    app.state.brain.speak_seconds = 0
    return TestClient(app)


def _hello(ws, role: str = "face") -> dict:
    ws.send_text(json.dumps({"type": "hello", "role": role}))
    return json.loads(ws.receive_text())


def test_health(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_welcome_contains_snapshot(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        msg = _hello(ws)
        assert msg["type"] == "welcome"
        assert msg["snapshot"]["state"] == "idle"
        assert client.get("/api/clients").json()[0]["role"] == "face"


def test_first_message_must_be_hello(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "ping"}))
        msg = json.loads(ws.receive_text())
        assert msg == {"type": "error", "code": "hello_required", "message": "第一個訊息必須是 hello"}


def test_ping_pong_and_invalid(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        _hello(ws)
        ws.send_text(json.dumps({"type": "ping", "nonce": "abc"}))
        assert json.loads(ws.receive_text()) == {"type": "pong", "nonce": "abc"}
        ws.send_text(json.dumps({"type": "nope"}))
        assert json.loads(ws.receive_text())["code"] == "invalid_message"


def test_patch_state_broadcasts(client: TestClient) -> None:
    with client.websocket_connect("/ws") as face, client.websocket_connect("/ws") as body:
        _hello(face, "face")
        _hello(body, "body")
        r = client.patch("/api/state", json={"emotion": "happy", "caption": "嗨"})
        assert r.json()["revision"] == 1
        for ws in (face, body):
            msg = parse_server_message(ws.receive_text())
            assert msg.type == "state"
            assert msg.snapshot.emotion.value == "happy"
            assert msg.snapshot.caption == "嗨"


def test_text_input_flow(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        _hello(ws)
        ws.send_text(json.dumps({"type": "text_input", "text": "你好"}))
        states = [json.loads(ws.receive_text())["snapshot"] for _ in range(3)]
        assert [s["state"] for s in states] == ["thinking", "speaking", "idle"]
        assert states[1]["caption"] == "你說：你好"


def test_touch_sleep_and_wake(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        _hello(ws, "body")
        ws.send_text(json.dumps({"type": "touch", "gesture": "long_press", "x": 0.5, "y": 0.5}))
        assert json.loads(ws.receive_text())["snapshot"]["state"] == "sleeping"
        ws.send_text(json.dumps({"type": "touch", "gesture": "double_tap", "x": 0.5, "y": 0.5}))
        assert json.loads(ws.receive_text())["snapshot"]["state"] == "idle"
