#!/usr/bin/env python3
"""範例工具（見 skills/SPEC.md §4）。

協定：從 stdin 讀一行參數 JSON；在 stdout 輸出 JSON Lines，最後一行必須是
{"type": "result", ...}。stderr 只當日誌。只用 Python 標準函式庫，確保跨平台。
"""
from __future__ import annotations

import json
import os
import sys
import traceback


class ToolError(Exception):
    """預期中的失敗：轉成 {"type":"result","ok":false,...}。"""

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


def data_dir() -> str:
    """技能專屬的可寫入資料夾（agent 提供 JOBS_DATA_DIR；手動測試時退回技能資料夾下的 .data/）。"""
    path = os.environ.get("JOBS_DATA_DIR") or os.path.join(
        os.environ.get("JOBS_SKILL_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".data")
    os.makedirs(path, exist_ok=True)
    return path


def run(params: dict) -> dict:
    text = params.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolError("缺少參數 text")
    emit({"type": "log", "level": "info", "message": f"收到 {len(text)} 個字"})
    return {
        "content": f"你說的是：{text}",
        "card": {"kind": "info", "title": "範例工具", "body": text},
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows 預設不是 UTF-8
    try:
        result = run(read_params())
        emit({"type": "result", "ok": True, **result})
    except ToolError as e:
        emit({"type": "result", "ok": False, "error": str(e), "retryable": e.retryable})
    except Exception as e:  # 非預期錯誤：細節寫 stderr，仍回報 result
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"工具內部錯誤：{e}", "retryable": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
