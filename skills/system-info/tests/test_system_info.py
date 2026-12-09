"""system-info 技能測試。system_open_app 以 dry run 測試，不會真的開啟程式。"""
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parents[1]
DRY = {"JOBS_SYSTEM_DRY_RUN": "1"}


def test_system_info_card(run_tool):
    run = run_tool(SKILL_DIR, "system_info", {})
    assert run.result["ok"] is True
    card = run.card
    assert card["kind"] == "info"
    assert card["title"] == "系統資訊"
    labels = [i["label"] for i in card["items"]]
    assert "CPU 核心數" in labels and "架構" in labels
    assert "作業系統" not in labels and "Python" not in labels  # 已在 body／只給模型
    cpu = next((i["value"] for i in card["items"] if i["label"] == "CPU 使用率"), None)
    assert cpu is not None and cpu.endswith("%") and 0 <= int(cpu[:-1]) <= 100
    assert any(label.startswith("記憶體") for label in labels)
    assert any(label.startswith("磁碟") for label in labels)
    assert all(isinstance(i["value"], str) and i["value"] for i in card["items"])


def test_open_app_rejects_unlisted(run_tool):
    run = run_tool(SKILL_DIR, "system_open_app", {"name": "cmd"}, env=DRY)
    assert run.result["ok"] is False
    assert "不允許" in run.result["error"]


@pytest.mark.skipif(sys.platform != "win32", reason="system_open_app 只支援 Windows")
def test_open_app_dry_run_windows(run_tool):
    run = run_tool(SKILL_DIR, "system_open_app", {"name": "記事本"}, env=DRY)
    assert run.result["ok"] is True
    assert run.card == {"kind": "quick_done", "title": "已開啟應用程式", "value": "記事本", "icon": "check"}
    assert run.events[0] == {"type": "log", "level": "info", "message": "dry run：不實際開啟 notepad.exe"}
    assert run_tool(SKILL_DIR, "system_open_app", {"name": "CALC.EXE"}, env=DRY).card["value"] == "小算盤"


@pytest.mark.skipif(sys.platform == "win32", reason="非 Windows 平台的行為")
def test_open_app_fails_on_other_platforms(run_tool):
    run = run_tool(SKILL_DIR, "system_open_app", {"name": "notepad"}, env=DRY)
    assert run.result["ok"] is False
    assert "Windows" in run.result["error"]
