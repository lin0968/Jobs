"""所有帳號共用的引擎：語言模型（llama-server，多個平行槽）、語音辨識（數個 whisper-server 輪流）、
朗讀（數個 MeloTTS 合成器）、網路搜尋。每個帳號的 Session 只拿這些物件來用，不自己啟動或關閉。"""
import os
import queue
import threading
from collections import deque

import numpy as np
from PySide6.QtCore import QObject, Signal

from app import downloader
from app.engine import LlamaEngine
from app.paths import DATA, inside
from app.search import WebSearch
from app.stt import WhisperEngine
from app.zh import speakable, to_simplified

LOADING, READY, FAILED = "載入中", "就緒", "失敗"


class WhisperPool:
    """數個 whisper-server，每次辨識交給目前最閒的那一個（一個伺服器一次只處理一段）。"""

    def __init__(self, count: int):
        threads = max(2, min(8, (os.cpu_count() or 8) // max(1, 2 * count)))
        self.engines = [WhisperEngine(log=DATA / f"whisper-server-{i + 1}.log", threads=threads) for i in range(count)]
        self.ready = []
        self.busy = {}
        self.lock = threading.Lock()

    def start(self):
        errors = []

        def one(engine):
            try:
                engine.start()
                with self.lock:
                    self.ready.append(engine)
                    self.busy[engine] = 0
            except Exception as e:
                errors.append(str(e))
        threads = [threading.Thread(target=one, args=(e,)) for e in self.engines]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if not self.ready:
            raise RuntimeError(errors[0] if errors else "語音辨識啟動失敗")

    def stop(self):
        for e in self.engines:
            e.stop()

    @property
    def has_idle(self) -> bool:
        """有沒有閒著的伺服器（即時字幕只在有空時做，說完的整句優先）。"""
        with self.lock:
            return any(self.busy[e] == 0 for e in self.ready)

    def transcribe(self, wav: bytes, hint: str = "", names: str = "") -> str:
        with self.lock:
            if not self.ready:
                raise RuntimeError("語音辨識還沒準備好")
            engine = min(self.ready, key=lambda e: self.busy[e])
            self.busy[engine] += 1
        try:
            return engine.transcribe(wav, hint, names)
        finally:
            with self.lock:
                self.busy[engine] -= 1


class TtsClient(QObject):
    """一個 Session 的朗讀：介面和桌面版的 TtsWorker 一樣（say、cancel、round、speed、jobs.empty()、
    ready／failed／audio 訊號），實際合成交給共用的 TtsPool。同一個 Session 的句子一定依序合成。"""
    ready = Signal()
    failed = Signal(str)
    audio = Signal(object, int, int, str)   # (float32 陣列, 取樣率, 第幾輪, 這段的文字)

    def __init__(self, pool, parent=None):
        super().__init__(parent)
        self.pool = pool
        self.round = 0
        self.speed = 1.0
        self.jobs = self                    # host.py 用 self.tts.jobs.empty() 判斷還有沒有句子要唸
        self._queue = deque()
        self._lock = threading.Lock()
        self._scheduled = False
        self._inflight = 0

    # ── 給 Session（Qt 主執行緒）呼叫 ─────────────────────────────────
    def say(self, text: str):
        text = speakable(text)
        if not text:
            return
        with self._lock:
            self._queue.append((self.round, text))
            if not self._scheduled:
                self._scheduled = True
                self.pool.submit(self)

    def cancel(self):
        self.round += 1

    def shutdown(self):
        self.round += 1
        with self._lock:
            self._queue.clear()

    def empty(self) -> bool:
        with self._lock:
            return not self._queue and not self._inflight

    def start(self):            # 與 QThread 版相容：共用池已經在跑
        pass

    def wait(self, _ms=None):
        return True

    # ── 給 TtsPool（背景執行緒）呼叫 ─────────────────────────────────
    def _take(self):
        with self._lock:
            while self._queue:
                rnd, text = self._queue.popleft()
                if rnd == self.round:
                    self._inflight += 1
                    return rnd, text
            self._scheduled = False
            return None

    def _finish(self):
        with self._lock:
            self._inflight -= 1
            if self._queue:
                self.pool.submit(self)      # 還有句子：重新排隊（_scheduled 維持 True）
            else:
                self._scheduled = False


class TtsPool:
    """數個 MeloTTS 合成器，各自一個執行緒；排隊的是「有句子要唸的 Session」，一次只處理它的一句。"""

    def __init__(self, count: int):
        self.count = max(1, count)
        self.ready_queue = queue.Queue()
        self.threads = []

    def _load(self):
        import sherpa_onnx
        d = downloader.tts_dir()
        fsts = [name for name in ("date.fst", "number.fst", "phone.fst") if (d / name).exists()]
        vits = sherpa_onnx.OfflineTtsVitsModelConfig(model="model.onnx", lexicon="lexicon.txt", tokens="tokens.txt")
        threads = max(1, min(4, (os.cpu_count() or 8) // (2 * self.count)))
        with inside(d):
            return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(vits=vits, num_threads=threads, provider="cpu"),
                rule_fsts=",".join(fsts), max_num_sentences=1))

    def start(self):
        for i in range(self.count):
            tts = self._load()          # 載入失敗直接丟出錯誤，由 EngineHub 標成失敗
            t = threading.Thread(target=self._work, args=(tts,), name=f"tts-{i + 1}", daemon=True)
            t.start()
            self.threads.append(t)

    def stop(self):
        for _ in self.threads:
            self.ready_queue.put(None)

    def submit(self, client: TtsClient):
        self.ready_queue.put(client)

    def _work(self, tts):
        while (client := self.ready_queue.get()) is not None:
            job = client._take()
            if job is None:
                continue
            rnd, text = job
            try:
                out = tts.generate(to_simplified(text), sid=0, speed=client.speed)
                if rnd == client.round and len(out.samples):
                    samples = np.asarray(out.samples, dtype=np.float32)
                    peak = float(np.abs(samples).max())
                    if peak > 0:                      # 模型輸出偏小聲，拉到固定音量
                        samples = samples * min(0.7 / peak, 8.0)
                    client.audio.emit(samples, out.sample_rate, rnd, text)
            except Exception as e:
                client.failed.emit(f"朗讀失敗：{e}")
            finally:
                client._finish()


class EngineHub(QObject):
    """啟動、持有並共用所有引擎；狀態改變時發出 changed（Session 用來更新「模型：就緒」之類的顯示）。"""
    changed = Signal()

    def __init__(self, parallel: int = 8, whisper: int = 2, tts: int = 3, backend: str | None = None):
        super().__init__()
        self.llm = LlamaEngine(backend=backend, parallel=parallel, log=DATA / "llama-server.log")
        self.stt = WhisperPool(whisper)
        self.tts = TtsPool(tts)
        self.search = WebSearch()           # 整台伺服器共用：被搜尋網站限流時大家一起休息
        self.states = {"llm": LOADING, "stt": LOADING, "tts": LOADING}
        self.errors = {}

    def start(self):
        for name, fn in (("llm", self.llm.start), ("stt", self.stt.start), ("tts", self.tts.start)):
            threading.Thread(target=self._start_one, args=(name, fn), name=f"start-{name}", daemon=True).start()

    def _start_one(self, name: str, fn):
        try:
            fn()
            self.states[name] = READY
        except Exception as e:
            self.states[name] = FAILED
            self.errors[name] = str(e) or type(e).__name__
            try:
                with open(DATA / "app.log", "a", encoding="utf-8") as f:
                    f.write(f"[engines] {name} 啟動失敗：{self.errors[name]}\n")
            except OSError:
                pass
        self.changed.emit()

    def stop(self):
        self.tts.stop()
        self.llm.stop()
        self.stt.stop()
