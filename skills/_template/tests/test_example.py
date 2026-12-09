"""範本工具的測試：以子程序執行（run_tool fixture 定義在 skills/conftest.py）。"""
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]


def test_echo(run_tool):
    run = run_tool(SKILL_DIR, "my_skill_example", {"text": "你好"})
    assert run.returncode == 0
    assert run.result["ok"] is True
    assert run.card == {"kind": "info", "title": "範例工具", "body": "你好"}


def test_missing_param(run_tool):
    run = run_tool(SKILL_DIR, "my_skill_example", {})
    assert run.result["ok"] is False
    assert run.result["retryable"] is False


def test_bad_json(run_tool):
    run = run_tool(SKILL_DIR, "my_skill_example", raw_stdin="not json\n")
    assert run.result["ok"] is False
