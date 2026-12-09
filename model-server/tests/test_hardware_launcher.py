from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest

from jobs_model_server import hardware
from jobs_model_server.__main__ import main
from jobs_model_server.config import LaunchConfig
from jobs_model_server.launcher import Launcher


def test_detect_structure() -> None:
    hw = hardware.detect()
    assert hw["os"] and hw["arch"]
    assert isinstance(hw["cpu_count"], int) and hw["cpu_count"] > 0
    assert hw["ram_gb"] is None or hw["ram_gb"] > 0
    assert isinstance(hw["gpus"], list)
    assert isinstance(hw["engines"], dict)
    rec = hw["recommendation"]
    assert {"profile", "llm", "stt", "tts", "reason"} <= set(rec)


@pytest.mark.parametrize(
    ("hw", "profile"),
    [
        ({"gpus": [{"vram_gb": 24}], "ram_gb": 64, "cpu_count": 16}, "local-vllm-cuda"),
        ({"gpus": [{"vram_gb": 8}], "ram_gb": 16, "cpu_count": 8}, "local-llamacpp"),
        ({"gpus": [], "apple_silicon": {"name": "M2"}, "ram_gb": 16, "cpu_count": 8}, "local-llamacpp"),
        ({"gpus": [], "ram_gb": 32, "cpu_count": 12}, "local-llamacpp"),
        ({"gpus": [], "ram_gb": 4, "cpu_count": 4}, "cloud-deepseek"),
        ({"gpus": [], "ram_gb": None, "cpu_count": None}, "cloud-deepseek"),
    ],
)
def test_recommend(hw: dict, profile: str) -> None:
    assert hardware.recommend(hw)["profile"] == profile


def test_cli_detect(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["detect"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "recommendation" in data


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_launcher_starts_waits_and_stops(tmp_path: Path) -> None:
    port = _free_port()
    launcher = Launcher(log_dir=tmp_path)
    mp = launcher.add(
        "llm-test",
        LaunchConfig(
            command=[sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
            cwd=str(tmp_path),
            ready_url=f"http://127.0.0.1:{port}/",
            ready_timeout=30,
        ),
    )
    await launcher.start_all()
    await launcher.wait_all()
    assert mp.status()["state"] == "ready", mp.status()
    proc = mp.proc
    assert proc is not None and proc.poll() is None
    launcher.stop_all()
    assert proc.poll() is not None
    assert mp.state == "stopped"


async def test_launcher_reports_early_exit(tmp_path: Path) -> None:
    launcher = Launcher(log_dir=tmp_path)
    mp = launcher.add(
        "llm-bad",
        LaunchConfig(command=[sys.executable, "-c", "raise SystemExit(3)"], ready_url="http://127.0.0.1:9/", ready_timeout=20),
    )
    await launcher.start_all()
    await launcher.wait_all()
    assert mp.status()["state"] == "exited"
    launcher.stop_all()


async def test_launcher_missing_executable(tmp_path: Path) -> None:
    launcher = Launcher(log_dir=tmp_path)
    mp = launcher.add("x", LaunchConfig(command=["definitely-not-a-real-exe-123"]))
    await launcher.start_all()
    assert mp.status()["state"] == "failed"
    launcher.stop_all()
