from fastapi.testclient import TestClient

from jarvis_hardware.main import Settings, create_app


def test_commands_reach_driver() -> None:
    app = create_app(Settings())
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok", "driver": "mock"}

    assert client.post("/commands", json={"type": "led", "color": "#ff0000"}).json() == {"ok": True}
    assert client.post("/commands", json={"type": "motion", "part": "head", "action": "nod"}).status_code == 200
    assert client.post("/commands", json={"type": "led", "color": "red"}).status_code == 422

    history = app.state.driver.history
    assert [c.type for c in history] == ["led", "motion"]
