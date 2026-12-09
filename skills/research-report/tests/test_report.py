"""research-report 測試：progress 事件順序與報告檔。"""
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
FAST = {"JOBS_REPORT_STEP_DELAY": "0"}


def test_progress_and_file(run_tool, tmp_path):
    run = run_tool(SKILL_DIR, "report_create", {"topic": "電動車市場 / 2027?"}, env=FAST)
    assert run.result["ok"] is True
    steps = [(e["progress"], e["step"]) for e in run.progress]
    assert steps == [(0.1, "蒐集資料"), (0.4, "整理大綱"), (0.7, "撰寫報告內容"), (1.0, "完成")]
    progress_values = [p for p, _ in steps]
    assert progress_values == sorted(progress_values)

    files = list((tmp_path / "data" / "reports").glob("*.md"))
    assert len(files) == 1
    assert files[0].name.endswith("-電動車市場-2027.md")
    text = files[0].read_text(encoding="utf-8")
    assert text.startswith("# 電動車市場 / 2027?")
    assert "範本草稿" in text

    card = run.card
    assert card["kind"] == "info"
    assert card["title"] == "報告草稿已建立"
    assert {"label": "檔案", "value": files[0].name} in card["items"]
    assert "範本" in run.result["content"]  # 誠實告知尚未由 AI 撰寫


def test_missing_or_too_long_topic(run_tool):
    assert run_tool(SKILL_DIR, "report_create", {}, env=FAST).result["ok"] is False
    long = run_tool(SKILL_DIR, "report_create", {"topic": "長" * 101}, env=FAST)
    assert long.result["ok"] is False
    assert long.progress == []
