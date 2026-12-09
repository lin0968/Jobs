#!/usr/bin/env python3
"""驗證技能倉庫中的所有技能（見 skills/SPEC.md）。

用法：
    python skills/scripts/validate.py            # 驗證 skills/ 下所有技能
    python skills/scripts/validate.py --root DIR # 驗證其他技能根目錄（測試用）

檢查項目：
- SKILL.md frontmatter 可解析（PyYAML）、符合 schema/skill.schema.json、name 等於資料夾名
- tools/*.json 符合 schema/tool.schema.json、檔名等於工具名、工具名全域唯一且不與 agent 內建工具同名
- parameters 是合法的 JSON Schema（draft 2020-12），required 皆出現在 properties
- confirm_template 中的 {佔位} 皆為參數名
- exec.entry 存在且位於技能資料夾內；requires.runtimes 涵蓋工具使用的 runtime
- 工具 platforms 為技能 platforms 的子集
- 有工具的技能必須有 tests/test_*.py

名稱以 `_` 或 `.` 開頭的資料夾，以及 schema/、scripts/ 不視為技能。
`_template/` 會以「範本模式」檢查（不比對資料夾名、不計入全域唯一）。
發現錯誤時結束碼為 1。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import yaml
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError
except ImportError as e:  # pragma: no cover
    sys.stderr.write(f"缺少相依套件（{e.name}）。請先執行：pip install -r skills/requirements-dev.txt\n")
    sys.exit(2)

SKILLS_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = SKILLS_ROOT / "schema"
RESERVED_DIRS = {"schema", "scripts"}
BUILTIN_TOOLS = {"ui_navigate", "skill_read"}  # agent 內建工具，技能不可同名
ALL_PLATFORMS = ["windows", "linux", "macos", "android", "ios"]
RUNTIME_SUFFIX = {"python": ".py", "node": (".js", ".mjs", ".cjs")}
PLACEHOLDER_RE = re.compile(r"\{([^{}]+)\}")


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, msg: str) -> None:
        self.errors.append(f"[錯誤] {where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        self.warnings.append(f"[警告] {where}: {msg}")


def load_schema(name: str) -> Draft202012Validator:
    with open(SCHEMA_DIR / name, encoding="utf-8") as f:
        schema = json.load(f)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def schema_errors(validator: Draft202012Validator, data: object) -> list[str]:
    out = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in err.absolute_path) or "(根)"
        out.append(f"{path}: {err.message}")
    return out


def split_frontmatter(text: str) -> tuple[str, str] | None:
    """回傳 (frontmatter 文字, 本文)；沒有 frontmatter 時回傳 None。"""
    text = text.lstrip("﻿")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[1:i]), "\n".join(lines[i + 1:])
    return None


def check_skill(skill_dir: Path, report: Report, skill_v: Draft202012Validator,
                tool_v: Draft202012Validator, tool_owners: dict[str, str], template: bool) -> None:
    where = skill_dir.name
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        report.error(where, "缺少 SKILL.md")
        return
    parts = split_frontmatter(skill_md.read_text(encoding="utf-8"))
    if parts is None:
        report.error(f"{where}/SKILL.md", "開頭必須是以 --- 包住的 YAML frontmatter")
        return
    fm_text, body = parts
    try:
        meta = yaml.safe_load(fm_text)
    except yaml.YAMLError as e:
        report.error(f"{where}/SKILL.md", f"frontmatter 不是合法的 YAML：{e}")
        return
    if not isinstance(meta, dict):
        report.error(f"{where}/SKILL.md", "frontmatter 必須是 YAML 物件（key: value）")
        return
    for msg in schema_errors(skill_v, meta):
        report.error(f"{where}/SKILL.md frontmatter", msg)
    if not template and meta.get("name") != skill_dir.name:
        report.error(f"{where}/SKILL.md", f"name「{meta.get('name')}」必須等於資料夾名「{skill_dir.name}」")
    if not body.strip():
        report.error(f"{where}/SKILL.md", "frontmatter 之後必須有給模型看的使用說明本文")

    skill_platforms = meta.get("platforms") or ALL_PLATFORMS
    requires = meta.get("requires") or {}
    declared_runtimes = requires.get("runtimes") if isinstance(requires, dict) else None

    tools_dir = skill_dir / "tools"
    tool_files = sorted(tools_dir.glob("*.json")) if tools_dir.is_dir() else []
    if tools_dir.is_dir():
        for other in tools_dir.iterdir():
            if other.is_file() and other.suffix != ".json":
                report.warn(f"{where}/tools", f"非 .json 檔案會被忽略：{other.name}")

    for tf in tool_files:
        twhere = f"{where}/tools/{tf.name}"
        try:
            tool = json.loads(tf.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            report.error(twhere, f"不是合法的 UTF-8 JSON：{e}")
            continue
        errs = schema_errors(tool_v, tool)
        for msg in errs:
            report.error(twhere, msg)
        if not isinstance(tool, dict):
            continue
        name = tool.get("name")
        if isinstance(name, str):
            if tf.stem != name:
                report.error(twhere, f"檔名必須等於工具名（應為 {name}.json）")
            if name in BUILTIN_TOOLS:
                report.error(twhere, f"工具名「{name}」與 agent 內建工具衝突")
            if not template:
                if name in tool_owners:
                    report.error(twhere, f"工具名「{name}」重複，已由技能「{tool_owners[name]}」定義")
                else:
                    tool_owners[name] = where

        params = tool.get("parameters")
        prop_names: set[str] = set()
        if isinstance(params, dict):
            try:
                Draft202012Validator.check_schema(params)
            except SchemaError as e:
                report.error(twhere, f"parameters 不是合法的 JSON Schema：{e.message}")
            props = params.get("properties") or {}
            if isinstance(props, dict):
                prop_names = set(props)
                for pname, pschema in props.items():
                    if isinstance(pschema, dict) and not pschema.get("description"):
                        report.warn(twhere, f"參數「{pname}」沒有 description，模型可能不知道怎麼填")
            for req in params.get("required") or []:
                if req not in prop_names:
                    report.error(twhere, f"required 中的「{req}」不在 properties 裡")

        template_str = tool.get("confirm_template")
        if isinstance(template_str, str):
            for ph in PLACEHOLDER_RE.findall(template_str):
                if ph not in prop_names:
                    report.error(twhere, f"confirm_template 的佔位「{{{ph}}}」不是參數名")
            if not tool.get("confirm"):
                report.warn(twhere, "有 confirm_template 但 confirm 不是 true，範本不會被使用")

        exec_ = tool.get("exec")
        if isinstance(exec_, dict) and isinstance(exec_.get("entry"), str):
            runtime = exec_.get("runtime")
            entry = (skill_dir / exec_["entry"]).resolve()
            try:
                entry.relative_to(skill_dir.resolve())
            except ValueError:
                report.error(twhere, f"exec.entry 必須在技能資料夾內：{exec_['entry']}")
            else:
                if not entry.is_file():
                    report.error(twhere, f"exec.entry 不存在：{exec_['entry']}")
                suffix = RUNTIME_SUFFIX.get(runtime)
                if suffix and not entry.name.endswith(suffix):
                    report.warn(twhere, f"runtime={runtime} 的 entry 副檔名通常是 {suffix}")
            if declared_runtimes is not None and runtime not in declared_runtimes:
                report.error(twhere, f"使用 runtime「{runtime}」，但 SKILL.md 的 requires.runtimes 沒有列出")
            elif declared_runtimes is None and runtime:
                report.warn(where, f"建議在 SKILL.md 宣告 requires.runtimes: [{runtime}]")

        tplat = tool.get("platforms")
        if isinstance(tplat, list):
            extra = [p for p in tplat if p not in skill_platforms]
            if extra:
                report.warn(twhere, f"工具 platforms 含技能未支援的平台：{extra}")

    if tool_files:
        tests_dir = skill_dir / "tests"
        has_tests = tests_dir.is_dir() and any(tests_dir.glob("test_*.py"))
        if not has_tests:
            report.error(where, "有工具的技能必須在 tests/ 放至少一個 test_*.py（可離線執行）")


def iter_skill_dirs(root: Path):
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name in RESERVED_DIRS or d.name.startswith((".", "_")):
            continue
        yield d


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="驗證技能倉庫")
    ap.add_argument("--root", type=Path, default=SKILLS_ROOT, help="技能根目錄（預設為 skills/）")
    ap.add_argument("--strict", action="store_true", help="警告也視為錯誤")
    args = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    root: Path = args.root.resolve()
    report = Report()
    skill_v = load_schema("skill.schema.json")
    tool_v = load_schema("tool.schema.json")
    tool_owners: dict[str, str] = {}

    skills = list(iter_skill_dirs(root))
    for d in skills:
        check_skill(d, report, skill_v, tool_v, tool_owners, template=False)
    template_dir = root / "_template"
    if template_dir.is_dir():
        check_skill(template_dir, report, skill_v, tool_v, tool_owners, template=True)

    for w in report.warnings:
        print(w)
    for e in report.errors:
        print(e)
    failed = bool(report.errors) or (args.strict and bool(report.warnings))
    status = "失敗" if failed else "通過"
    print(f"驗證{status}：{len(skills)} 個技能、{len(tool_owners)} 個工具、"
          f"{len(report.errors)} 個錯誤、{len(report.warnings)} 個警告")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
