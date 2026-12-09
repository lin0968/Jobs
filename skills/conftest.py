"""技能倉庫共用的 pytest 設定與 fixture。

`run_tool` 依照 SPEC.md §4 的協定以子程序執行工具：讀取 tools/<name>.json 的 exec 設定，
把參數 JSON 一行寫進 stdin，解析 stdout 的 JSON Lines，並檢查最後一行是 result。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

SKILLS_ROOT = Path(__file__).resolve().parent
EVENT_TYPES = {"progress", "log", "result"}


@dataclass
class ToolRun:
    returncode: int
    events: list[dict]
    stderr: str
    result: dict = field(default_factory=dict)

    @property
    def progress(self) -> list[dict]:
        return [e for e in self.events if e["type"] == "progress"]

    @property
    def card(self) -> dict | None:
        return self.result.get("card")


def _check_event(ev: dict) -> None:
    assert isinstance(ev, dict), f"事件必須是 JSON 物件：{ev!r}"
    assert ev.get("type") in EVENT_TYPES, f"未知的事件 type：{ev!r}"
    if ev["type"] == "progress":
        p = ev.get("progress")
        assert p is None or (isinstance(p, (int, float)) and 0 <= p <= 1), f"progress 必須為 0–1 或 null：{ev!r}"
    elif ev["type"] == "result":
        assert isinstance(ev.get("ok"), bool), f"result 必須有 ok：{ev!r}"
        if ev["ok"]:
            assert "content" in ev, f"成功的 result 必須有 content：{ev!r}"
            if "card" in ev and ev["card"] is not None:
                assert isinstance(ev["card"].get("kind"), str), f"card 必須有 kind：{ev!r}"
        else:
            assert isinstance(ev.get("error"), str) and ev["error"], f"失敗的 result 必須有 error：{ev!r}"


def run_tool_process(skill_dir: Path, tool_name: str, params: dict | None = None, *,
                     data_dir: Path, env: dict | None = None, raw_stdin: str | None = None) -> ToolRun:
    skill_dir = Path(skill_dir).resolve()
    tool = json.loads((skill_dir / "tools" / f"{tool_name}.json").read_text(encoding="utf-8"))
    exec_ = tool["exec"]
    assert exec_["runtime"] == "python", "測試 runner 目前只支援 runtime=python"
    cmd = [sys.executable, str(skill_dir / exec_["entry"]), *exec_.get("args", [])]
    full_env = {**os.environ,
                "JOBS_SKILL_DIR": str(skill_dir),
                "JOBS_DATA_DIR": str(data_dir),
                "JOBS_LOCALE": "zh-TW",
                "JOBS_PLATFORM": {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")}
    # 確保工具自行處理 UTF-8（agent 不會替工具設定這些變數）
    full_env.pop("PYTHONIOENCODING", None)
    full_env.pop("PYTHONUTF8", None)
    full_env.update(env or {})
    stdin = raw_stdin if raw_stdin is not None else json.dumps(params or {}, ensure_ascii=False) + "\n"
    timeout = exec_.get("timeout_ms", 30000) / 1000
    proc = subprocess.run(cmd, input=stdin.encode("utf-8"), capture_output=True, cwd=skill_dir,
                          env=full_env, timeout=timeout)
    stdout = proc.stdout.decode("utf-8")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    events = []
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as e:  # pragma: no cover - 失敗時給清楚訊息
            raise AssertionError(f"stdout 有非 JSON 行：{line!r}\nstderr:\n{stderr}") from e
        _check_event(ev)
        events.append(ev)
    assert events, f"工具沒有輸出任何事件。stderr:\n{stderr}"
    assert events[-1]["type"] == "result", f"最後一行必須是 result：{events[-1]!r}"
    assert sum(1 for e in events if e["type"] == "result") == 1, "result 只能出現一次"
    return ToolRun(proc.returncode, events, stderr, events[-1])


@pytest.fixture
def run_tool(tmp_path):
    """執行工具：run_tool(skill_dir, "tool_name", {...}, env={...})，回傳 ToolRun。

    預設每個測試使用獨立的 JOBS_DATA_DIR（tmp_path / "data"）；可用 data_dir= 覆蓋。
    """
    default_data = tmp_path / "data"
    default_data.mkdir()

    def _run(skill_dir, tool_name, params=None, *, env=None, data_dir=None, raw_stdin=None) -> ToolRun:
        return run_tool_process(skill_dir, tool_name, params, data_dir=Path(data_dir or default_data),
                                env=env, raw_stdin=raw_stdin)

    return _run
