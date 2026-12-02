"""長時間任務：研究報告（UI-12B）與會議紀錄（UI-12A）。

研究報告分三步：規劃大綱（JSON）→ 逐節撰寫（串流，邊寫邊算字數）→ 存成 Markdown。
進度＝已寫字數／預計字數，是真的進度，不是假的動畫；可以中途取消。
4B 一次寫長文容易重複或離題，所以一節一節寫，每節只要求 250～350 字。
"""
import re
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

import config
from ..engine import abort
from ..zh import ensure_traditional

SECTION_CHARS = 300
OUTLINE_SCHEMA = {"type": "object", "required": ["title", "sections"], "additionalProperties": False,
                  "properties": {"title": {"type": "string"},
                                 "sections": {"type": "array", "minItems": 4, "maxItems": 6, "items": {"type": "string"}}}}


def output_dir(folder: Path | None = None) -> Path:
    """報告存放位置：桌面版是「文件\\小賈維斯報告」，雲端版是每個帳號自己的資料夾。"""
    if folder is None:
        from ..installinfo import known_folder         # Windows 才有，雲端版不會走到這裡
        folder = known_folder(0x05) / f"{config.APP_NAME}報告"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def safe_name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|\r\n]+', "", text).strip()[:40] or "報告"


class _Cancellable(QThread):
    progress = Signal(int, str)             # (百分比, 目前在做什麼)
    finished_ok = Signal(str, str, str)     # (檔案路徑, 標題, 給使用者聽的總結)
    failed = Signal(str)

    def __init__(self, engine, parent=None, out_dir: Path | None = None):
        super().__init__(parent)
        self.engine = engine
        self.out_dir = out_dir
        self.holder = []
        self.cancelled = False
        self.percent, self.step = 0, ""

    def cancel(self):
        self.cancelled = True
        for conn in self.holder:
            abort(conn)

    def report(self, percent: int, step: str):
        self.percent, self.step = percent, step
        self.progress.emit(percent, step)

    def write(self, messages, max_tokens: int, on_chars=lambda n: None) -> str:
        text = ""
        for kind, value in self.engine.chat(messages, temperature=0.6, max_tokens=max_tokens, holder=self.holder):
            if self.cancelled:
                raise InterruptedError()
            if kind == "text":
                text += value
                on_chars(len(text))
        return ensure_traditional(text.strip())


class ReportTask(_Cancellable):
    def __init__(self, engine, topic: str, search=None, parent=None, out_dir: Path | None = None):
        super().__init__(engine, parent, out_dir)
        self.topic = topic
        self.search = search

    def run(self):
        try:
            self._run()
        except InterruptedError:
            pass
        except Exception as e:
            if not self.cancelled:
                self.failed.emit(str(e) or type(e).__name__)

    def _run(self):
        topic = self.topic
        self.report(2, "正在規劃報告大綱")
        refs = ""
        if self.search is not None and self.search.available:       # 有網路就先查一次，給模型參考
            results = self.search.search(f"{topic} 研究") or []
            refs = "\n".join(f"- {r['title']}：{r['snippet'][:160]}" for r in results[:5])
        plan = self.engine.ask_json([
            {"role": "system", "content": "你是研究助理，用繁體中文規劃研究報告。只輸出 JSON。"},
            {"role": "user", "content": f"主題：{topic}\n請訂一個報告標題，並列出 4 到 6 個章節名稱"
                                        f"（第一節是前言或背景，最後一節是結論與建議；每個名稱 4 到 12 個字）。"
                                        + (f"\n可參考的網路資料：\n{refs}" if refs else "")}],
            OUTLINE_SCHEMA, max_tokens=320, holder=self.holder)
        if self.cancelled:
            raise InterruptedError()
        title = ensure_traditional(str(plan.get("title") or f"{topic}研究報告")).strip()
        sections = [ensure_traditional(str(s)).strip() for s in plan.get("sections") or [] if str(s).strip()][:6]
        if len(sections) < 3:
            sections = ["前言", f"{topic}的現況", "主要議題與分析", "結論與建議"]
        total = SECTION_CHARS * len(sections)
        done, bodies = 0, []
        for i, name in enumerate(sections, 1):
            self.report(5 + int(90 * done / total), f"正在撰寫第 {i} 節：{name}")

            def tick(n, base=done, label=f"正在撰寫第 {i} 節：{name}"):
                self.report(min(95, 5 + int(90 * (base + min(n, SECTION_CHARS)) / total)), label)

            body = self.write([
                {"role": "system", "content": "你是研究助理，用繁體中文撰寫研究報告的其中一節。內容具體、條理清楚，避免空話與重複；"
                                              "不要寫章節標題，不要使用 Markdown 符號或條列，直接寫成 2 到 3 段文字。"},
                {"role": "user", "content": f"報告標題：{title}\n全部章節：{'、'.join(sections)}\n"
                                            f"請撰寫「{name}」這一節，約 250 到 350 字。"
                                            + (f"\n可參考的網路資料（未經查證，只當參考）：\n{refs}" if refs else "")}],
                max_tokens=700, on_chars=tick)
            bodies.append(body)
            done += SECTION_CHARS
        self.report(97, "正在存檔")
        stamp = time.strftime("%Y-%m-%d %H:%M")
        lines = [f"# {title}", "", f"> {stamp}　由{config.APP_NAME}以本機模型撰寫，內容請自行查證。", ""]
        for name, body in zip(sections, bodies):
            lines += [f"## {name}", "", body, ""]
        if refs:
            lines += ["## 參考資料（網路搜尋摘要）", "", refs, ""]
        path = output_dir(self.out_dir) / f"{safe_name(title)}_{time.strftime('%Y%m%d-%H%M')}.md"
        path.write_text("\n".join(lines), "utf-8")
        self.report(100, "完成")
        self.finished_ok.emit(str(path), title, f"研究報告「{title}」完成了，共 {len(sections)} 節")


class MinutesTask(_Cancellable):
    """把會議內容（剪貼簿裡的逐字稿或筆記）整理成重點、決議與待辦。沒有可靠的進度，畫面用 UI-12A。"""

    def __init__(self, engine, source: str, parent=None, out_dir: Path | None = None):
        super().__init__(engine, parent, out_dir)
        self.source = source[:6000]

    def run(self):
        try:
            text = self.write([
                {"role": "system", "content": "你是會議記錄助理，用繁體中文整理會議紀錄。只根據提供的內容，不要編造。"},
                {"role": "user", "content": "請把下面的會議內容整理成三個部分，每部分用條列（每行以「- 」開頭）：\n"
                                            "## 重點\n## 決議\n## 待辦事項（寫出負責人與期限，沒有就寫「未定」）\n\n"
                                            f"會議內容：\n{self.source}"}],
                max_tokens=900)
        except InterruptedError:
            return
        except Exception as e:
            if not self.cancelled:
                self.failed.emit(str(e) or type(e).__name__)
            return
        todo_part = text.split("待辦", 1)[1] if "待辦" in text else ""
        todos = len(re.findall(r"^\s*[-*•]\s*\S", todo_part, re.M))
        points = len(re.findall(r"^\s*[-*•]\s*\S", text.split("決議", 1)[0], re.M))
        path = output_dir(self.out_dir) / f"會議紀錄_{time.strftime('%Y%m%d-%H%M')}.md"
        path.write_text(f"# 會議紀錄\n\n> {time.strftime('%Y-%m-%d %H:%M')}　由{config.APP_NAME}整理\n\n{text}\n", "utf-8")
        self.finished_ok.emit(str(path), "會議紀錄", f"會議紀錄整理好了，有 {points} 個重點、{todos} 項待辦")
