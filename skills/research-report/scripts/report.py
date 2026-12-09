#!/usr/bin/env python3
"""report_create：長時間任務範例。依序回報 progress 事件，最後把 Markdown 報告寫入資料夾。

目前報告內容是**範本**（尚未接上 LLM 撰寫；TODO），結果會如實告知。協定見 skills/SPEC.md §4。
- JOBS_REPORT_STEP_DELAY：每個步驟之間的秒數（預設 0.8；測試設 0）
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from datetime import datetime

STEPS = [(0.1, "蒐集資料"), (0.4, "整理大綱"), (0.7, "撰寫報告內容"), (1.0, "完成")]
MAX_TOPIC_LEN = 100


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


def data_dir() -> str:
    path = os.environ.get("JOBS_DATA_DIR") or os.path.join(
        os.environ.get("JOBS_SKILL_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".data")
    os.makedirs(path, exist_ok=True)
    return path


def safe_filename(topic: str) -> str:
    """保留中英文與數字，其餘換成 -；避免 Windows 不允許的字元。"""
    name = re.sub(r"[^\w一-鿿]+", "-", topic, flags=re.UNICODE).strip("-_")
    return name[:40] or "report"


def render(topic: str, created: datetime) -> str:
    return f"""# {topic}

> 建立時間：{created:%Y-%m-%d %H:%M}
> ⚠️ 這是自動產生的**範本草稿**：目前尚未接上 AI 撰寫，以下各節內容需要再補充。

## 摘要

（待補：用三到五句話說明「{topic}」的重點與結論。）

## 背景

（待補：為什麼要研究「{topic}」、目前的狀況。）

## 重點整理

1. （待補）
2. （待補）
3. （待補）

## 結論與建議

（待補）

## 參考資料

- （待補）
"""


def run(params: dict) -> dict:
    topic = params.get("topic")
    if not isinstance(topic, str) or not topic.strip():
        raise ToolError("缺少參數 topic（報告主題）")
    topic = " ".join(topic.split())
    if len(topic) > MAX_TOPIC_LEN:
        raise ToolError(f"主題太長了（最多 {MAX_TOPIC_LEN} 字），請說得精簡一點")
    try:
        delay = max(0.0, float(os.environ.get("JOBS_REPORT_STEP_DELAY", "0.8")))
    except ValueError:
        delay = 0.8

    created = datetime.now()
    out_dir = os.path.join(data_dir(), "reports")
    os.makedirs(out_dir, exist_ok=True)
    filename = f"{created:%Y%m%d-%H%M%S}-{safe_filename(topic)}.md"
    path = os.path.join(out_dir, filename)

    content = ""
    for progress, step in STEPS:
        emit({"type": "progress", "progress": progress, "step": step})
        if step == "撰寫報告內容":
            content = render(topic, created)  # TODO：改成呼叫 model-server 撰寫真正內容
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
        if step != "完成":
            time.sleep(delay)
    emit({"type": "log", "level": "info", "message": f"報告已寫入 {path}"})

    return {
        "content": (f"已建立「{topic}」的報告檔：{path}。注意：目前只是範本草稿（標題與章節架構），"
                    f"尚未由 AI 撰寫實際內容，請如實告訴使用者需要再補充內容。"),
        "card": {
            "kind": "info",
            "title": "報告草稿已建立",
            "body": f"已建立「{topic}」的報告範本，目前只有章節架構，內容尚待補充。",
            "items": [
                {"label": "主題", "value": topic},
                {"label": "檔案", "value": filename},
                {"label": "字數", "value": str(len(content))},
            ],
            "summary": "AI 撰寫內容的功能尚未完成，這份是範本草稿。",
        },
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        emit({"type": "result", "ok": True, **run(read_params())})
    except ToolError as e:
        emit({"type": "result", "ok": False, "error": str(e), "retryable": e.retryable})
    except OSError as e:
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"無法寫入報告檔：{e}", "retryable": True})
    except Exception as e:
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"報告工具內部錯誤：{e}", "retryable": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
