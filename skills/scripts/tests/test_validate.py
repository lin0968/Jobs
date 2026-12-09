"""validate.py 的測試：真實倉庫要通過；範本複製後要通過；常見錯誤要被抓到。"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILLS_ROOT = Path(__file__).resolve().parents[2]
VALIDATE = SKILLS_ROOT / "scripts" / "validate.py"


def validate(root: Path | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(VALIDATE)] + (["--root", str(root)] if root else [])
    proc = subprocess.run(cmd, capture_output=True)
    proc.stdout = proc.stdout.decode("utf-8")
    return proc


def test_repository_is_valid():
    proc = validate()
    assert proc.returncode == 0, proc.stdout


@pytest.fixture
def skill_root(tmp_path) -> Path:
    """以 _template 建立一個只有一個技能（my-skill）的暫時倉庫。"""
    shutil.copytree(SKILLS_ROOT / "_template", tmp_path / "my-skill",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def test_template_copy_is_valid(skill_root):
    proc = validate(skill_root)
    assert proc.returncode == 0, proc.stdout


def _edit_tool(root: Path, **changes) -> None:
    path = root / "my-skill" / "tools" / "my_skill_example.json"
    tool = json.loads(path.read_text(encoding="utf-8"))
    tool.update(changes)
    path.write_text(json.dumps(tool, ensure_ascii=False), encoding="utf-8")


def _set_frontmatter(root: Path, old: str, new: str) -> None:
    path = root / "my-skill" / "SKILL.md"
    path.write_text(path.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")


@pytest.mark.parametrize("mutate, expected", [
    (lambda r: _set_frontmatter(r, "name: my-skill", "name: other-skill"), "必須等於資料夾名"),
    (lambda r: _set_frontmatter(r, "version: 0.1.0", "version: 1.0"), "version"),
    (lambda r: _set_frontmatter(r, "tags: [example]", "platforms: [windows, beos]"), "beos"),
    (lambda r: _set_frontmatter(r, "tags: [example]", "tag: [typo]"), "tag"),
    (lambda r: _edit_tool(r, name="MySkill"), "name"),
    (lambda r: _edit_tool(r, exec={"runtime": "python", "entry": "scripts/missing.py"}), "不存在"),
    (lambda r: _edit_tool(r, exec={"runtime": "python", "entry": "../outside.py"}), "entry"),
    (lambda r: _edit_tool(r, parameters={"type": "array"}), "parameters"),
    (lambda r: _edit_tool(r, parameters={"type": "object", "properties": {"a": {"type": "nope"}}}),
     "不是合法的 JSON Schema"),
    (lambda r: _edit_tool(r, parameters={"type": "object", "properties": {}, "required": ["x"]}), "required"),
    (lambda r: _edit_tool(r, confirm=True, confirm_template="確定要{nope}嗎？"), "佔位"),
    (lambda r: _edit_tool(r, platforms=["dos"]), "dos"),
    (lambda r: _edit_tool(r, exec={"runtime": "node", "entry": "scripts/example.py"}), "requires.runtimes"),
    (lambda r: shutil.rmtree(r / "my-skill" / "tests"), "tests/"),
    (lambda r: (r / "my-skill" / "SKILL.md").write_text("# 沒有 frontmatter\n", encoding="utf-8"), "frontmatter"),
])
def test_errors_are_reported(skill_root, mutate, expected):
    mutate(skill_root)
    proc = validate(skill_root)
    assert proc.returncode == 1, proc.stdout
    assert expected in proc.stdout


def test_duplicate_and_builtin_tool_names(skill_root):
    shutil.copytree(skill_root / "my-skill", skill_root / "my-other")
    path = skill_root / "my-other" / "SKILL.md"
    path.write_text(path.read_text(encoding="utf-8").replace("name: my-skill", "name: my-other"), encoding="utf-8")
    proc = validate(skill_root)
    assert proc.returncode == 1
    assert "重複" in proc.stdout

    shutil.rmtree(skill_root / "my-other")
    tools = skill_root / "my-skill" / "tools"
    (tools / "my_skill_example.json").rename(tools / "ui_navigate.json")
    tool = json.loads((tools / "ui_navigate.json").read_text(encoding="utf-8"))
    tool["name"] = "ui_navigate"
    (tools / "ui_navigate.json").write_text(json.dumps(tool), encoding="utf-8")
    proc = validate(skill_root)
    assert proc.returncode == 1
    assert "內建工具" in proc.stdout
