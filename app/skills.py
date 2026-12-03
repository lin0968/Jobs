"""技能（skill）＋工具（tool）：讓 AI 助手執行電腦上的動作，例如播放音樂。這個檔案不依賴 Qt。

每個技能是 skills/ 底下的一個資料夾：
  SKILL.md    開頭的 name / title / description / triggers 給程式用；內文是給模型看的使用說明
              （什麼時候用、參數怎麼填、範例、什麼時候不要用）
  tool.json   工具的參數格式（JSON Schema，parameters）與執行設定（run，交給 handler）
  handler.py  實際執行：run(arguments, settings) 回傳給模型看的結果文字；
              可另外提供 available(settings)（不能用時回傳原因）、stop()、pause()、resume()、
              speech_hint()（這時候使用者可能說的指令，給語音辨識當提示）

流程（在 ChatWorker 的背景執行緒）：
  1. 使用者的話含有某個技能的觸發詞（triggers）才往下判斷，平常聊天不多花時間。
  2. 請模型輸出 JSON：要不要用工具、用哪個、參數是什麼。格式由伺服器強制（json_schema），
     所以小模型也一定會回合法的工具呼叫。（實測：讓模型自己決定呼叫工具時，4B 只對 9/12，
     0.8B 完全不會呼叫；單獨問一次判斷就穩定得多，見 search.py。）
  3. 執行工具，把結果附在這次的訊息後面，讓模型用一句話回覆使用者。
"""
import importlib.util
import json
import re
import threading
from pathlib import Path

from .paths import ROOT

SKILLS_DIR = ROOT / "skills"

ROUTER = (
    "使用者剛剛說：「{question}」\n\n"
    "你可以使用下面的工具。請判斷這句話是不是要你現在執行其中一個工具。\n"
    "只有使用者明確要你做這件事時才使用；只是聊天、詢問相關資訊、或不確定時，不要使用工具。\n\n"
    "{tools}\n\n"
    # 試過把「查天氣這類即時資料」也算進 request：天氣問句沒有變準，反而把「今天好熱喔」「天氣預報準不準」
    # 誤判成要查天氣（JOBS 路由測試）。天氣的各種問法改由 jobs/intents.py 的規則處理。
    "只輸出 JSON，先填 request：這句話是不是在要求你「現在去做」某個動作？"
    "發問（誰、什麼、為什麼、怎麼）、聊天、請你推薦、解釋或自己唱歌，都是 false。\n"
    "request 為 false 或不需要工具：{{\"request\": false, \"tool\": \"none\"}}；"
    "使用工具：{{\"request\": true, \"tool\": \"工具名稱\", \"arguments\": {{參數}}}}"
)

RESULT = (
    "\n\n（系統已執行工具「{title}」，使用者看不到這段說明。結果：{result}\n"
    "請根據結果用一句簡短、口語的話回覆使用者；失敗的話簡短說明原因。不要提到工具、JSON 或程式。）"
)


def _frontmatter(text: str) -> tuple[dict, str]:
    """解析 SKILL.md 開頭 --- 之間的「key: value」。"""
    m = re.match(r"﻿?---\s*\n(.*?)\n---\s*\n?(.*)", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, m.group(2)


class Skill:
    def __init__(self, folder: Path):
        meta, body = _frontmatter((folder / "SKILL.md").read_text("utf-8"))
        self.folder = folder
        self.name = meta.get("name") or folder.name
        self.title = meta.get("title") or self.name
        self.description = meta.get("description", "")
        self.triggers = [t.strip().lower() for t in re.split(r"[,，、]", meta.get("triggers", "")) if t.strip()]
        self.guide = body.strip()
        tool = json.loads((folder / "tool.json").read_text("utf-8"))
        self.parameters = tool["parameters"]
        self.settings = tool.get("run", {})
        spec = importlib.util.spec_from_file_location(f"skill_{self.name}", folder / "handler.py")
        self.handler = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.handler)
        self.problem = None         # 不能用的原因；None 代表可以用（check() 之後才確定）

    def check(self):
        try:
            available = getattr(self.handler, "available", None)
            self.problem = available(self.settings) if available else None
        except Exception as e:
            self.problem = f"檢查失敗：{e}"

    def triggered(self, text: str) -> bool:
        text = text.lower()
        return any(t in text for t in self.triggers)

    def run(self, arguments: dict):
        """回傳給模型看的文字；handler 也可以回傳 {"text": 文字, "view": 畫面, "handoff": 交給主程式處理的動作}。"""
        try:
            result = self.handler.run(arguments, self.settings)
            return result if isinstance(result, dict) else str(result)
        except Exception as e:
            return f"執行失敗：{e}"

    def call(self, hook: str, *args):
        """呼叫 handler 的選用函式（stop、pause、resume），沒有就跳過。"""
        fn = getattr(self.handler, hook, None)
        if fn is None:
            return None
        try:
            return fn(*args)
        except Exception:
            return None


class Skills:
    def __init__(self, folder: Path = SKILLS_DIR):
        self.items: list[Skill] = []
        self.errors: list[str] = []
        self.checked = threading.Event()
        for sub in sorted(folder.iterdir()) if folder.is_dir() else []:
            if (sub / "SKILL.md").exists():
                try:
                    self.items.append(Skill(sub))
                except Exception as e:      # 一個技能寫壞了不影響其他技能和整個程式
                    self.errors.append(f"技能 {sub.name} 載入失敗：{e}")

    def check(self) -> list[str]:
        """檢查每個技能能不能用（例如需要的程式在不在）。可能要一兩秒，請在背景執行。"""
        for s in self.items:
            s.check()
        self.checked.set()
        return [f"{s.title}：{s.problem}" for s in self.items if s.problem]

    @property
    def usable(self) -> list[Skill]:
        return [s for s in self.items if s.problem is None]

    def decide(self, engine, messages: list[dict], question: str, holder: list | None = None):
        """判斷這句話要不要用工具。要的話回傳 (技能, 參數)，否則 None。"""
        if not self.checked.wait(timeout=5):
            return None
        candidates = [s for s in self.usable if s.triggered(question)]
        if not candidates:
            return None
        tools = "\n\n".join(f"## 工具：{s.name}（{s.title}）\n{s.description}\n參數格式："
                            f"{json.dumps(s.parameters, ensure_ascii=False)}\n\n{s.guide}" for s in candidates)
        # 先回答 request（是不是要求做事），再選工具：小模型直接選工具時，連發問都會當成要播放
        request = {"type": "boolean"}
        schema = {"anyOf": [{"type": "object", "additionalProperties": False, "required": ["request", "tool"],
                             "properties": {"request": request, "tool": {"type": "string", "enum": ["none"]}}}]
                  + [{"type": "object", "additionalProperties": False, "required": ["request", "tool", "arguments"],
                      "properties": {"request": request, "tool": {"type": "string", "enum": [s.name]},
                                     "arguments": s.parameters}}
                     for s in candidates]}
        ask = messages[:-1] + [{"role": "user", "content": ROUTER.format(question=question, tools=tools)}]
        try:
            answer = engine.ask_json(ask, schema, max_tokens=160, holder=holder)
        except Exception:
            return None
        if answer.get("request") is not True:
            return None
        skill = next((s for s in candidates if s.name == answer.get("tool")), None)
        if skill is None:
            return None
        return skill, answer.get("arguments") or {}

    def each(self, hook: str, *args) -> list:
        return [s.call(hook, *args) for s in self.items]

    def speech_hint(self) -> str:
        return "、".join(h for h in self.each("speech_hint") if h)

    def add(self, tool):
        """加入程式內建的工具（不是 skills\\ 資料夾裡的）。介面要和 Skill 一樣：
        name、title、description、triggers、guide、parameters、problem、triggered()、run()、call()。
        同名的資料夾技能會被取代（例如 JOBS 介面的音樂工具取代 skills\\yt_music）。"""
        self.items = [s for s in self.items if s.name != tool.name] + [tool]


def result_text(result) -> str:
    return str(result.get("text", "")) if isinstance(result, dict) else str(result)


def with_result(message: dict, skill: Skill, result) -> dict:
    """回傳一份附上工具結果的使用者訊息（原訊息不動）。"""
    note = RESULT.format(title=skill.title, result=result_text(result))
    content = message["content"]
    if isinstance(content, str):
        return dict(message, content=content + note)
    return dict(message, content=[dict(part, text=part["text"] + note) if part.get("type") == "text" else part
                                  for part in content])
