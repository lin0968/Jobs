"""背景執行緒：一般工作、模型對話串流、朗讀合成。"""
import queue

import numpy as np
from PySide6.QtCore import QThread, Signal

from . import downloader
from .engine import abort
from .paths import inside
from .search import with_reference
from .skills import with_result
from .zh import speakable, to_simplified


class Task(QThread):
    """在背景跑一個函式，結束時發出 ok(結果) 或 failed(訊息)。"""
    ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self):
        try:
            self.ok.emit(self.fn(*self.args))
        except Exception as e:  # 要把任何錯誤帶回介面顯示
            self.failed.emit(str(e) or type(e).__name__)


class ChatWorker(QThread):
    text = Signal(str)
    done = Signal(dict)       # timings
    failed = Signal(str)
    tool = Signal(str, object)  # (技能名稱, 結果)：開始執行時是空字串；完成時是文字，或 {"text", "view", "handoff"}

    def __init__(self, engine, messages, search=None, question="", parent=None, skills=None):
        super().__init__(parent)
        self.engine, self.messages = engine, messages
        self.search, self.question = search, question     # search 給了才會嘗試上網查資料
        self.skills = skills                               # skills 給了才會判斷要不要用工具
        self.holder = []
        self.cancelled = False

    def run(self):
        try:
            messages = self.messages
            used_tool = False
            if self.skills is not None:
                # 使用者要你做事（例如播放音樂）：先執行工具，再把結果交給模型回覆
                picked = self.skills.decide(self.engine, messages, self.question, self.holder)
                if self.cancelled:
                    return
                if picked:
                    skill, arguments = picked
                    self.tool.emit(skill.title, "")
                    result = skill.run(arguments)
                    self.tool.emit(skill.title, result)
                    if self.cancelled:
                        return
                    if isinstance(result, dict) and result.get("handoff"):
                        return              # 交回主程式處理（例如 JOBS 介面的換頁、家電），不用模型再回覆
                    messages = messages[:-1] + [with_result(messages[-1], skill, result)]
                    used_tool = True
            if self.search is not None and not used_tool:
                # 需要時在背景搜尋，把結果附在這次的訊息後面；介面上完全不顯示，失敗就照常回答
                results = self.search.lookup(self.engine, messages, self.question, self.holder)
                if self.cancelled:
                    return
                if results:
                    messages = messages[:-1] + [with_reference(messages[-1], results)]
            for kind, value in self.engine.chat(messages, holder=self.holder):
                if self.cancelled:
                    return
                (self.text if kind == "text" else self.done).emit(value)
        except Exception as e:
            if not self.cancelled:
                self.failed.emit(str(e) or type(e).__name__)

    def cancel(self):
        self.cancelled = True
        for conn in self.holder:
            abort(conn)


class TtsWorker(QThread):
    """載入 sherpa-onnx 朗讀模型，逐句合成。"""
    ready = Signal()
    failed = Signal(str)
    audio = Signal(object, int, int, str)   # (float32 陣列, 取樣率, 第幾輪, 這段的文字)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs = queue.Queue()
        self.round = 0        # cancel() 會加一，舊一輪的句子就不再合成、不再播放
        self.speed = 1.0

    def say(self, text: str):
        text = speakable(text)
        if text:
            self.jobs.put((self.round, text))

    def cancel(self):
        self.round += 1

    def shutdown(self):
        self.round += 1
        self.jobs.put(None)

    def run(self):
        try:
            import sherpa_onnx
            d = downloader.tts_dir()
            fsts = [name for name in ("date.fst", "number.fst", "phone.fst") if (d / name).exists()]
            vits_cfg = sherpa_onnx.OfflineTtsVitsModelConfig(
                model="model.onnx", lexicon="lexicon.txt", tokens="tokens.txt")
            with inside(d):     # 模型路徑可能含中文，見 paths.inside
                tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(vits=vits_cfg, num_threads=4, provider="cpu"),
                    rule_fsts=",".join(fsts), max_num_sentences=1))
        except Exception as e:
            self.failed.emit(f"朗讀模型載入失敗：{e}")
            return
        self.ready.emit()
        while (job := self.jobs.get()) is not None:
            rnd, text = job
            if rnd != self.round:
                continue
            try:
                out = tts.generate(to_simplified(text), sid=0, speed=self.speed)
            except Exception as e:
                self.failed.emit(f"朗讀失敗：{e}")
                continue
            if rnd == self.round and len(out.samples):
                samples = np.asarray(out.samples, dtype=np.float32)
                peak = float(np.abs(samples).max())
                if peak > 0:                      # 模型輸出偏小聲，拉到固定音量
                    samples = samples * min(0.7 / peak, 8.0)
                self.audio.emit(samples, out.sample_rate, rnd, text)


class DownloadWorker(QThread):
    progress = Signal(object, object, str)   # (已完成位元組, 總位元組, 目前檔案名稱)；Qt 的 int 只有 32 位元，超過 2 GB 會變負數
    finished_ok = Signal()
    failed = Signal(str)

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = items
        self.cancelled = False

    def run(self):
        total = sum(i.size for i in self.items)
        base = 0
        try:
            for item in self.items:
                downloader.fetch(item, lambda n, b=base, i=item: self.progress.emit(b + n, total, i.label),
                                 lambda: self.cancelled)
                base += item.size
            self.finished_ok.emit()
        except downloader.Cancelled:
            pass
        except Exception as e:
            self.failed.emit(str(e))

