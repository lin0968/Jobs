#!/usr/bin/env python3
"""system_open_app（僅 Windows）：開啟白名單中的應用程式。

這是「平台限定的系統功能技能」範例：工具定義填 platforms: ["windows"]，agent 在其他平台不會註冊它；
腳本本身也再檢查一次平台。只允許白名單內的程式，絕不執行任意指令。
- JOBS_SYSTEM_DRY_RUN=1：只檢查、不真的開啟（測試用）
"""
from __future__ import annotations

import json
import os
import sys
import traceback

# 名稱（含中文別名，比對時不分大小寫）→ (顯示名稱, 執行檔)
APPS: dict[str, tuple[str, str]] = {}
for aliases, display, exe in [
    (("notepad", "記事本"), "記事本", "notepad.exe"),
    (("calc", "calculator", "小算盤", "計算機"), "小算盤", "calc.exe"),
    (("paint", "mspaint", "小畫家"), "小畫家", "mspaint.exe"),
    (("explorer", "檔案總管"), "檔案總管", "explorer.exe"),
]:
    for alias in aliases:
        APPS[alias] = (display, exe)


class ToolError(Exception):
    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def read_params() -> dict:
    raw = sys.stdin.buffer.read().decode("utf-8-sig").strip()
    if not raw:
        return {}
    try:
        params = json.loads(raw.splitlines()[0])
    except json.JSONDecodeError as e:
        raise ToolError(f"參數不是合法的 JSON：{e}") from e
    if not isinstance(params, dict):
        raise ToolError("參數必須是 JSON 物件")
    return params


def run(params: dict) -> dict:
    name = params.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ToolError("缺少參數 name（應用程式名稱）")
    key = name.strip().lower()
    if key.endswith(".exe"):
        key = key[:-4]
    if key not in APPS:
        allowed = "、".join(sorted({d for d, _ in APPS.values()}))
        raise ToolError(f"不允許開啟「{name}」。目前可開啟：{allowed}")
    display, exe = APPS[key]
    if sys.platform != "win32":
        raise ToolError("這個工具只能在 Windows 上使用")

    if os.environ.get("JOBS_SYSTEM_DRY_RUN", "").strip().lower() in ("1", "true", "yes"):
        emit({"type": "log", "level": "info", "message": f"dry run：不實際開啟 {exe}"})
    else:
        try:
            os.startfile(exe)  # type: ignore[attr-defined]  # 只存在於 Windows
        except OSError as e:
            raise ToolError(f"無法開啟{display}：{e}") from e
    return {
        "content": f"已開啟{display}（{exe}）。",
        "card": {"kind": "quick_done", "title": "已開啟應用程式", "value": display, "icon": "check"},
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        emit({"type": "result", "ok": True, **run(read_params())})
    except ToolError as e:
        emit({"type": "result", "ok": False, "error": str(e), "retryable": e.retryable})
    except Exception as e:
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"開啟應用程式時發生錯誤：{e}", "retryable": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
