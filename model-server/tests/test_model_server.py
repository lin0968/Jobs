from fastapi.testclient import TestClient

from jarvis_models.config import Settings
from jarvis_models.main import create_app

client = TestClient(create_app(Settings()))


def test_health() -> None:
    assert client.get("/health").json() == {"llm": "echo", "stt": "echo", "tts": "echo"}


def test_chat() -> None:
    r = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "嗨"}]})
    assert r.json()["choices"][0]["message"] == {"role": "assistant", "content": "你說：嗨"}


def test_transcription() -> None:
    r = client.post("/v1/audio/transcriptions", files={"file": ("a.wav", b"1234", "audio/wav")})
    assert r.json()["text"] == "（收到 4 bytes 音訊）"


def test_speech() -> None:
    r = client.post("/v1/audio/speech", json={"input": "你好"})
    assert r.headers["content-type"] == "audio/wav"
    assert r.content[:4] == b"RIFF"
