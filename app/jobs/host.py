"""Ssun JOBS 介面的主控：把小賈維斯的語音流程轉成設計稿的畫面（UI-01～UI-13），推給網頁顯示。

繼承原本的 MainWindow（它已經整合模型、語音辨識、朗讀、喚醒詞、聲紋、使用者、技能），
那個視窗平常隱藏，按畫面右上的齒輪才出現，當作「設定與對話紀錄」視窗。

一句話的處理順序（見 intents.py）：
  畫面情境（確認／失敗／響鈴）→ 介面操作 → 家電 → 鬧鐘提醒 → 附近美食 → 天氣 → 報告／會議紀錄 → 換頁
  → 都不是：交給模型（先判斷要不要用工具：JOBS 內建工具、播放音樂等技能），再不是就一般聊天。
"""
import ctypes
import json
import math
import os
import re
import subprocess
import time
from datetime import datetime

import numpy as np
from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox)

import config
from ..paths import DATA, ROOT
from ..wake import WakeWorker, split_words
from ..window import MainWindow
from . import intents, places, timeparse, weather
from .alarms import Alarms
from .browser import open_ui
from .home import DeviceError, Home
from .intents import PAGE_NAMES, Intent
from .music import WebMusic
from .report import MinutesTask, ReportTask
from .server import Server
from .tools import TOOLS

FUNCTION_PAGES = ("monitor", "drive", "docs", "butler")
RESULT_KINDS = ("info", "done", "device", "list")
LIST_SECONDS = 300              # 清單（附近美食）沒人理多久後自動收掉
CONFIRM_SECONDS = 15
WINDOW_RANGE = (10, 300)        # 喚醒後免喚醒時間（秒）可設定的範圍
WINDOW_MIN_LEFT = 1.5           # 免喚醒時間只剩這麼一點：不再接著聽，直接結束這次對話
# whisper 對雜音常「聽出」這些片尾字幕，當作沒說話
HALLUCINATIONS = re.compile(r"(謝謝觀看|謝謝收看|請不吝點贊|訂閱|字幕由|字幕提供|字幕製作|Zither Harp|Amara|明鏡與點點)")
NOISE_TAGS = re.compile(r"[（(\[【][^）)\]】]*[）)\]】]")       # 「（音樂）」「[掌聲]」這類標註
FILLERS = re.compile(r"^[嗯啊喔哦呃欸誒哈唉咦嘿呵噢恩]+$")          # 只有語助詞


def _unclear(text: str) -> bool:
    """聽不出內容：空白、雜音被聽成片尾字幕、只有標點或「（音樂）」這類標註。"""
    rest = NOISE_TAGS.sub("", text or "").strip()
    return not rest or bool(HALLUCINATIONS.search(rest)) or not re.search(r"[\w一-鿿]", rest)


def _filler(text: str) -> bool:
    """只有「嗯」「啊」這類語助詞（跟續聆聽時多半是旁邊的人或電視的聲音）。"""
    return bool(FILLERS.match(re.sub(r"[\W_]+", "", text or "")))


def _battery():
    class PowerStatus(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
    s = PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) or s.BatteryFlag & 128 or s.BatteryLifePercent > 100:
        return None, False          # 沒有電池（桌機）
    return int(s.BatteryLifePercent), s.ACLineStatus == 1


def _online() -> bool:
    flags = ctypes.c_ulong()
    return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(flags), 0))


def _volume_key(direction: str, level: int | None = None):
    """用 Windows 的音量鍵調整系統音量（每按一次約 2%）。set：先按到 0 再往上按到 level%。"""
    if direction == "set":
        presses = [(0xAE, 50), (0xAF, round(max(0, min(100, level or 0)) / 2))]
    else:
        key = {"up": 0xAF, "down": 0xAE, "mute": 0xAD, "unmute": 0xAD}[direction]
        presses = [(key, 5 if direction in ("up", "down") else 1)]
    for key, times in presses:
        for _ in range(times):
            ctypes.windll.user32.keybd_event(key, 0, 0, 0)
            ctypes.windll.user32.keybd_event(key, 0, 2, 0)


PLATFORM_CHOICES = (("auto", "自動（中國大陸用 Bilibili，其他地方用 YouTube）"), ("youtube", "YouTube"),
                    ("bilibili", "Bilibili"))        # 優酷的內嵌播放器在 Edge 不能播，桌面版不用


class JobsWindow(MainWindow):
    web_action = Signal(dict)

    def __init__(self):
        # MainWindow 建構時就會呼叫被覆寫的方法，所以這些狀態要先準備好
        self.server = None
        self.page, self.prev_page, self.overlay = "standby", "home", None
        self.session = False            # 一次對話進行中（聽、想、回答、跟續對話）
        self.window_until = 0.0         # 免喚醒時間到什麼時候（time.monotonic()）：喚醒、點球、回答完都重新計算
        self.followup_listen = False    # 現在是不用喚醒詞的跟續聆聽（聽到雜音不回話，用剩下的時間繼續聽）
        self.awaiting = None            # "confirm"／"error"／"ring"
        self.pending = None
        self.handoff_bubble = None
        self.partial_busy, self.partial_seq = False, 0
        self.level_now, self.level_sent = 0.0, -1.0
        self.last_json = ""
        self.last_device = None
        self.last_report = None
        self.task = None                # 研究報告／會議紀錄
        self.ringing = None
        self.wx_brief = None
        self.status_info = {"online": True, "battery": None, "charging": False}
        self.quitting = False
        self.started_at = time.monotonic()
        super().__init__()
        self.setWindowTitle(f"{config.APP_NAME}　設定與對話紀錄")
        self.home = Home(self._data_dir() / "home.json")
        self.home.offline = self.settings["sim_offline"]
        self.alarms = Alarms(self._data_dir() / "alarms.json")
        for tool in TOOLS:
            self.skills.add(tool)
        self.wake.partials = True
        self.wake.speech.connect(self._on_speech)
        self.wake.partial.connect(self._on_partial)
        self.wake.level.connect(self._on_level)
        self.player.started.connect(self._on_tts_started)
        self.web_action.connect(self._on_web_action)

        self.server = self._make_server()
        self.music = self._make_music()
        self.timers = []
        for ms, fn in ((1000, self._tick), (66, self._send_level), (30_000, self._refresh_status),
                       (30 * 60_000, self._refresh_weather)):
            t = QTimer(self)
            t.timeout.connect(fn)
            t.start(ms)
            self.timers.append(t)
        self.idle_timer = QTimer(self, singleShot=True)
        self.idle_timer.timeout.connect(self._on_idle)
        self.followup_timer = QTimer(self, singleShot=True)
        self.followup_timer.timeout.connect(self._maybe_followup)
        self.pending_timer = QTimer(self, singleShot=True)
        self.pending_timer.timeout.connect(self._pending_timeout)
        self.ring_timer = QTimer(self)
        self.ring_timer.timeout.connect(self._ring_tick)
        self.tool_timer = QTimer(self, singleShot=True)
        self.tool_timer.timeout.connect(self._tool_slow)
        self._refresh_status()
        self._refresh_weather()

    # ── 雲端多人版（cloud/session.py）覆寫這些方法 ──────────────────────
    def _data_dir(self):
        """家電、鬧鐘等資料放哪裡（雲端版：每個帳號自己的資料夾）。"""
        return DATA

    def _reports_dir(self):
        """報告存哪裡；None＝「文件\\小賈維斯報告」。"""
        return None

    def _report_saved(self) -> tuple[str, str]:
        """報告存好時（朗讀的說法, 畫面上的小字）。"""
        return "已經存到文件資料夾。", "已存到 文件\\" + config.APP_NAME + "報告"

    def _make_server(self):
        return Server(ROOT / "web", on_action=self.web_action.emit)

    def _make_music(self):
        """播放音樂／影片的工具：在 JOBS 畫面裡播（取代要外部腳本的資料夾技能 skills/yt_music）。雲端版換成 cloud/music.py。"""
        music = WebMusic(lambda msg: self.server.hub.publish("music", msg), self.settings)
        self.skills.add(music)
        return music

    def _transcribe(self, wav: bytes, hint: str = "") -> str:
        # 語音辨識都帶入喚醒詞，跟續對話中先叫名字時才不會聽錯
        return self.whisper.transcribe(wav, hint, "、".join(self._wake_words()))

    def _set_volume(self, direction: str, level: int | None = None):
        _volume_key(direction, level)

    def _locate(self, done):
        """「附近」要用的位置：呼叫 done(位置, 說明)。位置是 {"lat", "lon", "acc"}，None＝不知道（改用設定的城市找），
        說明＝為什麼不知道（會唸給使用者聽，空字串用預設說法）。桌面版試 Windows 定位服務（筆電通常有），
        雲端版向瀏覽器要（cloud/session.py）。"""
        self._run(places.windows_location, lambda loc: done(loc, ""), lambda _m: done(None, ""))

    def _open_settings(self, on: bool = True):
        if on:
            self.show()
            self.raise_()
            self.activateWindow()
        else:
            self.hide()

    def _show_settings_window(self):
        self._open_settings(True)

    def _send(self, text: str, speaker: int | None = None) -> bool:
        """音樂／影片在播時「關閉影片」「停止播放」「暫停一下」「繼續播放」：不經模型直接處理（快，小模型也不會判斷錯）。"""
        music = getattr(self, "music", None)
        mode = music.quick(text) if music is not None else None
        if mode is None:
            return super()._send(text, speaker)
        name = self.profiles.items[speaker]["name"].strip() if speaker is not None else ""
        self.chat.add_user(text, name or None)
        self.history.append({"role": "user", "content": f"{name}：{text}" if name else text})
        self._reply(music.run({"mode": mode, "query": ""}), followup=False)
        return True

    def _model_busy(self) -> bool:
        return super()._model_busy() or self.task is not None      # 研究報告還在用目前的模型

    # ── 啟動與結束 ──────────────────────────────────────────────────
    def start_ui(self):
        self.server.start()
        self._push()
        avail = QGuiApplication.primaryScreen().availableGeometry()
        h = min(940, int(avail.height() * 0.9))
        w = int((h - 40) * config.JOBS_CANVAS[0] / config.JOBS_CANVAS[1]) + 16
        self.browser = open_ui(self.server.url, DATA / "edge", self.settings["fullscreen"], (w, h))
        if not self.browser:
            self.show()             # 沒有 Edge：網頁開在預設瀏覽器，這個視窗留著，關掉它就結束程式
            self.statusBar().showMessage("找不到 Microsoft Edge，介面已用預設瀏覽器開啟。", 10000)

    def quit_app(self):
        self.quitting = True
        if self.server is not None:
            self.server.hub.publish("bye", "1")     # 網頁自己關掉
        browser = getattr(self, "browser", None)
        if hasattr(browser, "poll") and browser.poll() is None:
            try:
                browser.wait(1.5)           # 給網頁一點時間自己關
            except Exception:
                browser.terminate()         # 關不掉就直接結束 Edge 視窗（它用的是自己的設定檔，不影響平常的 Edge）
        self.close()
        QApplication.quit()

    def closeEvent(self, event):
        if not self.quitting and self.server is not None and self.server.hub.ever_connected:
            event.ignore()           # 設定視窗只是隱藏；關掉 JOBS 畫面才結束程式
            self.hide()
            return
        for t in self.timers:
            t.stop()
        if self.task is not None:
            self.task.cancel()
            self.task.wait(3000)
        if self.server is not None:
            self.server.stop()
        super().closeEvent(event)
        QApplication.quit()

    # ── 推送畫面狀態 ────────────────────────────────────────────────
    def _push(self):
        if self.server is None:
            return
        state = {"page": self.page, "overlay": self.overlay, "brand": config.JOBS_BRAND,
                 "status": self.status_info, "weather": self.wx_brief}
        text = json.dumps(state, ensure_ascii=False, default=str)
        if text != self.last_json:
            self.last_json = text
            self.server.hub.publish("state", text)
        idle = self.page == "home" and self.overlay is None and not self.session
        if idle and not self.idle_timer.isActive():
            self.idle_timer.start(max(10, int(self.settings["standby_after"])) * 1000)
        elif not idle:
            self.idle_timer.stop()

    def _show(self, overlay):
        self.overlay = overlay
        self._push()

    def _go(self, page: str):
        if page != self.page:
            self.prev_page = self.page
            self.page = page
        if self.overlay is not None and self.overlay.get("kind") != "progress":
            self.overlay = None
        self._push()

    def _update_status(self):
        super()._update_status()
        self._push()

    def _on_level(self, rms: float):
        self.level_now = max(self.level_now, rms)

    def _send_level(self):
        if self.server is None:
            return
        db = 20 * math.log10(max(self.level_now, 1e-6))
        lv = round(min(1.0, max(0.0, (db + 55) / 43)), 2)
        self.level_now *= 0.5
        if abs(lv - self.level_sent) >= 0.03:
            self.level_sent = lv
            self.server.hub.publish("level", str(lv))

    def _refresh_status(self):
        battery, charging = _battery()
        self.status_info = {"online": _online(), "battery": battery, "charging": charging}
        self._push()

    def _refresh_weather(self):
        def ok(brief):
            self.wx_brief = {k: brief[k] for k in ("temp", "text", "icon")}
            self._push()

        def failed(_message):
            self.wx_brief = None
            self._push()
        self._run(weather.now_brief, ok, failed, self.settings["city"])

    def _tick(self):
        """每秒：檢查鬧鐘、網頁是否已關閉。"""
        for item in self.alarms.due():
            self._alarm_due(item)
        hub = self.server.hub if self.server else None
        if hub and hub.ever_connected and hub.connected == 0 and time.monotonic() - hub.last_seen > 3:
            self.quit_app()          # JOBS 畫面關掉了
        elif hub and not hub.ever_connected and time.monotonic() - self.started_at > 45 and not self.isVisible():
            self.show()              # 網頁一直沒連上：至少讓使用者看得到程式
            self.statusBar().showMessage("Ssun JOBS 畫面沒有開啟，可以在這裡操作，或重新開啟程式。", 15000)

    def _on_idle(self):
        if self.page == "home" and self.overlay is None and not self.session:
            self._go("standby")

    # ── 麥克風與一次對話的開始、結束 ────────────────────────────────
    def _mic_wanted(self) -> bool:
        return super()._mic_wanted() or getattr(self, "session", False)

    def _on_woke(self, slot: int, key: str, score: float):
        if self.recording or self.enrolling:
            return super()._on_woke(slot, key, score)
        self.followup_timer.stop()
        if self.ringing:
            self._stop_ring(silent=True)
        self.session = True
        self.partial_seq += 1
        super()._on_woke(slot, key, score)
        # 喚醒後偵測執行緒已自己進入聽指令：把「幾秒內沒開口就放棄」改成免喚醒時間
        self.wake.command_wait = self._start_window(followup=False)
        self._show({"kind": "listening", "text": ""})

    def _window_seconds(self) -> float:
        lo, hi = WINDOW_RANGE
        return float(min(hi, max(lo, int(self.settings["conversation_seconds"]))))

    def _start_window(self, followup: bool) -> float:
        """從現在起重新計算免喚醒時間，回傳秒數。followup：這次是回答完後不用喚醒詞的跟續聆聽。"""
        self.followup_listen = followup
        seconds = self._window_seconds()
        self.window_until = time.monotonic() + seconds
        return seconds

    def _resume_window(self):
        """跟續聆聽時聽到的是雜音：不回話、不延長，用這段免喚醒時間剩下的秒數繼續聽。"""
        if not self.session or self.listening:
            return
        left = self.window_until - time.monotonic()
        if left < WINDOW_MIN_LEFT:
            return self._end_session()
        self._wake_setup()
        if not self.mic.active:
            return self._end_session()
        self.partial_seq += 1
        self._show({"kind": "followup"})
        self.listening = True
        self.wake.set_mode(WakeWorker.COMMAND, wait=left)
        self._push()

    def _listen_now(self):
        """不用喚醒詞，直接開始聽（點畫面上的球、空白鍵）。"""
        if self.llm_state != "就緒" or self.stt_state != "就緒" or self.recording:
            return
        self._cancel_chat()
        self._stop_speaking()
        self.session = True
        self.partial_seq += 1
        self._wake_setup()
        if not self.mic.active:
            self._end_session()
            return
        self._duck_music()
        self._chime()
        self.listening = True
        self.wake.set_mode(WakeWorker.COMMAND, wait=self._start_window(followup=False))
        self._show({"kind": "listening", "text": ""})

    def _on_speech(self):
        """跟續對話中開始說話：畫面從「我在這裡」換成「我在聽」。"""
        if self.session and (self.overlay or {}).get("kind") in ("followup", "answer", *RESULT_KINDS):
            self._show({"kind": "listening", "text": ""})

    def _on_partial(self, samples):
        if self.partial_busy or not self.session or (self.overlay or {}).get("kind") != "listening":
            return
        self.partial_busy = True
        seq = self.partial_seq

        def ok(text):
            self.partial_busy = False
            if seq == self.partial_seq and (self.overlay or {}).get("kind") == "listening" and text:
                self._show({"kind": "listening", "text": text})

        def failed(_message):
            self.partial_busy = False
        from ..audio import to_wav
        self._run(self._transcribe, ok, failed, to_wav(samples), self.skills.speech_hint())

    def _on_wake_command(self, samples):
        self.partial_seq += 1
        text = (self.overlay or {}).get("text", "") if (self.overlay or {}).get("kind") == "listening" else ""
        super()._on_wake_command(samples)
        if self.awaiting not in ("confirm", "error"):
            self._show({"kind": "thinking", "text": text})

    def _on_no_command(self):
        super()._on_no_command()
        if self.awaiting in ("confirm", "error"):
            return                  # 確認畫面自己有逾時
        self._end_session()

    def _end_session(self):
        self.session = False
        self.followup_listen, self.window_until = False, 0.0     # 之後要再說喚醒詞才會聽
        self.followup_timer.stop()
        if self.listening:
            self.listening = False
            self.talk.set_recording(False)
        kind = (self.overlay or {}).get("kind")
        keep = kind in ("progress", "ring", "list") or (kind == "task" and self.task is not None) \
            or self.awaiting in ("confirm", "error")
        if not keep:
            self.overlay = None
        elif kind == "list":
            self.overlay = {**self.overlay, "follow": False}     # 清單留著（點一下或 Esc 關閉），拿掉「可以繼續說」
        self._wake_setup()          # 不用喚醒詞時就把麥克風關掉
        self._push()

    def _wake_words(self) -> list[str]:
        words = []
        for p in self.profiles.items:
            if p["enabled"]:
                words += [w for w in split_words(p["wake_words"]) if w not in words]
        return words or [config.WAKE_WORD]

    def _strip_wake(self, text: str) -> str:
        """去掉句首的喚醒詞（跟續對話中使用者常會先叫一聲名字）。"""
        t = text.strip()
        for _ in range(2):
            t = intents.CALL.sub("", t)
            for w in sorted(self._wake_words(), key=len, reverse=True):
                if t.lower().startswith(w.lower()):
                    t = re.sub(r"^[，,。．.！!？?\s]+", "", t[len(w):])
            t = intents.WAKE.sub("", t)
        return t.strip()

    def _on_transcribed(self, text: str, speaker=None):
        self.transcribing = False
        self._update_status()
        text = (text or "").strip()
        if _unclear(text) or (self.followup_listen and _filler(text)):
            if self.awaiting in ("confirm", "error"):
                return
            if self.followup_listen:
                return self._resume_window()     # 沒叫我、也聽不出內容：多半是雜音，不回話
            self._reply("抱歉，我沒聽清楚，可以再說一次嗎？")      # 剛叫醒（或點球）時才問
            return
        command = self._strip_wake(text)
        if not re.search(r"[\w一-鿿]", command):
            return self._relisten()          # 只叫了名字：接著聽要說什麼
        self._handle(command, speaker)

    def _relisten(self):
        self.session = True
        self.partial_seq += 1
        self._wake_setup()
        if not self.mic.active:
            return self._end_session()
        self._chime()
        self.listening = True
        self.wake.set_mode(WakeWorker.COMMAND, wait=self._start_window(followup=False))
        self._show({"kind": "listening", "text": ""})

    def _talk_down(self):
        self.followup_listen = False        # 設定視窗的按住說話：明確在跟我說
        super()._talk_down()

    def _send_typed(self):
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.session = True
            self._handle(text, None)

    # ── 一句話的處理 ────────────────────────────────────────────────
    def _context(self) -> intents.Context:
        return intents.Context(awaiting=self.awaiting, task_running=self.task is not None,
                               last_device=self.last_device, default_city=self.settings["city"])

    def _handle(self, text: str, speaker=None):
        self.session = True
        self.followup_timer.stop()
        intent = intents.match(text, self._context())
        if self.awaiting in ("confirm", "error") and (intent is None or intent.kind not in ("confirm", "cancel", "retry")):
            self._clear_pending()    # 說了別的事：放棄等待中的確認
        if intent is not None:
            name = self.profiles.items[speaker]["name"].strip() if speaker is not None else ""
            self.chat.add_user(text, name or None)
            self.history.append({"role": "user", "content": f"{name}：{text}" if name else text})
            self._do(intent)
            return
        clean = intents.WAKE.sub("", text).strip() or text
        self._show({"kind": "thinking", "text": clean})
        if not self._send(clean, speaker):
            if self.llm_state == "失敗":
                self._reply("AI 模型現在無法使用，請到設定頁的「模型來源」檢查。")
            elif self.llm_state != "就緒":
                self._reply("模型還在載入，請稍等一下。")
            else:
                self._reply("我還在處理上一件事，請稍等一下。")

    def _reply(self, text: str, overlay=None, followup: bool = True, spoken: str | None = None):
        """腳本回覆：寫進對話紀錄、顯示畫面、朗讀，說完後進入跟續對話。spoken：朗讀的內容和寫進紀錄的不同時（例如清單只唸前幾家）。"""
        if self.handoff_bubble is not None:
            self.handoff_bubble.set_text(text)
            self.handoff_bubble = None
        else:
            self.chat.add_ai(text)
        self.history.append({"role": "assistant", "content": text})
        self._show(overlay or {"kind": "answer", "text": text})
        self.allow_followup = followup
        if self.speak.isChecked() and self.tts_state == "就緒":
            self.tts.say(spoken or text)
        self._after_reply()

    def _after_reply(self):
        if self.session:
            hold = 4000 if (self.overlay or {}).get("kind") in RESULT_KINDS else 800
            if not (self.speak.isChecked() and self.tts_state == "就緒"):
                hold = max(hold, 2500)
            self.followup_timer.start(hold)

    def _maybe_followup(self):
        """說完了：進入「我在這裡，可以繼續說」（UI-11），免喚醒時間（預設 60 秒）內不用喚醒詞就能接著說。
        時間從說完的這一刻重新計算；時間到還沒說出指令就結束這次對話，之後要再叫名字。"""
        if not self.session:
            return
        busy = (self.listening or self.transcribing or self.chat_worker is not None or self.player.playing
                or not self.tts.jobs.empty() or self.ringing is not None
                or getattr(self, "places_busy", False))     # 還在找附近的店（模型交給工具後，對話先結束了）
        if busy:
            self.followup_timer.start(400)
            return
        if not getattr(self, "allow_followup", True) or any(self.skills.each("playing")):
            self._end_session()     # 音樂在播時不聽（歌聲會被當成說話）
            return
        self._wake_setup()
        if not self.mic.active:
            self._end_session()
            return
        if self.awaiting in ("confirm", "error"):
            self.followup_listen = False
            wait = CONFIRM_SECONDS              # 確認／失敗畫面有自己的逾時
        else:
            # 清單（附近美食）留在畫面上讓使用者看、點，只加上「可以繼續說」的提示
            self._show({**self.overlay, "follow": True} if (self.overlay or {}).get("kind") == "list" else {"kind": "followup"})
            wait = self._start_window(followup=True)
        self.listening = True
        self.wake.set_mode(WakeWorker.COMMAND, wait=float(wait))
        self._push()

    # ── 模型的回覆 ──────────────────────────────────────────────────
    def _on_text(self, piece: str):
        super()._on_text(piece)
        kind = (self.overlay or {}).get("kind")
        speaking = self.speak.isChecked() and self.tts_state == "就緒"
        if kind in RESULT_KINDS:
            self._show({**self.overlay, "text": self.reply.strip()})
        elif not speaking and kind in ("thinking", "answer", "task"):
            self._show({"kind": "answer", "text": self.reply.strip()})

    def _on_tts_started(self, tag):
        if not isinstance(tag, str) or not tag or not self.session:
            return
        if (self.overlay or {}).get("kind") in ("thinking", "answer", "task", "followup"):
            self._show({"kind": "answer", "text": tag})

    def _on_done(self, timings: dict):
        super()._on_done(timings)

    def _on_chat_finished(self):
        super()._on_chat_finished()
        self.tool_timer.stop()
        self.allow_followup = True
        self._after_reply()

    def _on_player_idle(self):
        super()._on_player_idle()
        if self.session and not self.followup_timer.isActive():
            self.followup_timer.start(500)

    def _on_chat_failed(self, message: str):
        super()._on_chat_failed(message)
        last = next((m["content"] for m in reversed(self.history) if m["role"] == "user"), "")
        self._fail("剛剛沒有完成", "要再試一次嗎？", lambda: self._handle(str(last), self.speaker), art="refresh")

    def _on_tool(self, title: str, result):
        super()._on_tool(title, result)
        if result == "":
            self.tool_title = title
            self.tool_timer.start(800)          # 超過 0.8 秒才顯示「正在處理」（UI-12A）
            return
        self.tool_timer.stop()
        if isinstance(result, dict) and result.get("handoff"):
            self.handoff_bubble = self.bubble   # 模型判斷要用 JOBS 的工具：照腳本流程做
            self._do(result["handoff"])
        elif isinstance(result, dict) and result.get("view"):
            self._show(result["view"])

    def _tool_slow(self):
        if (self.overlay or {}).get("kind") == "thinking":
            self._show({"kind": "task", "title": "正在處理…", "text": getattr(self, "tool_title", "處理中"), "icon": "doc"})

    # ── 確認、失敗 ──────────────────────────────────────────────────
    def _ask(self, question: str, on_yes, art: str = "homePower"):
        self.awaiting = "confirm"
        self.pending = {"yes": on_yes}
        self.pending_timer.start(CONFIRM_SECONDS * 1000)
        self._reply(question, {"kind": "confirm", "question": question, "art": art})

    def _fail(self, title: str, sub: str, retry=None, art: str = "acOffline"):
        self.awaiting = "error"
        self.pending = {"retry": retry}
        self.pending_timer.start(30_000)
        spoken = f"{title}，{sub}" if retry else title
        self._reply(spoken, {"kind": "error", "title": title, "sub": sub, "art": art, "retry": retry is not None})

    def _clear_pending(self):
        self.awaiting = None
        self.pending = None
        self.pending_timer.stop()

    def _pending_timeout(self):
        if self.awaiting in ("confirm", "error"):
            self._clear_pending()            # 逾時不執行，回原畫面
            self._end_session()
            self._show(None)

    def _confirm(self):
        pending = self.pending or {}
        self._clear_pending()
        if pending.get("yes"):
            pending["yes"]()

    def _cancel(self):
        self._clear_pending()
        self._reply("好的，已取消。")

    def _retry(self):
        pending = self.pending or {}
        self._clear_pending()
        if pending.get("retry"):
            pending["retry"]()
        else:
            self._end_session()

    # ── 執行意圖 ────────────────────────────────────────────────────
    def _do(self, intent: Intent):
        k, a = intent.kind, intent.args
        if k == "confirm":
            return self._confirm()
        if k == "cancel":
            return self._cancel()
        if k == "retry":
            return self._retry()
        if k == "stop_ring":
            return self._stop_ring()
        if k == "snooze":
            return self._snooze()
        if k == "nav":
            self._go(a["page"])
            self.history.append({"role": "assistant", "content": f"（已切換到{PAGE_NAMES[a['page']]}）"})
            return self._end_session()
        if k == "back":
            self._go(self.prev_page if self.prev_page != self.page else "home")
            return self._end_session()
        if k == "settings":
            self._open_settings(a["open"])
            return self._end_session()
        if k == "volume":
            self._set_volume(a["dir"], a.get("level"))
            return self._reply({"up": "好的，大聲一點了。", "down": "好的，小聲一點了。", "mute": "已經靜音了。",
                                "unmute": "聲音已經打開了。"}.get(a["dir"]) or f"好的，音量調到 {a.get('level')}%。",
                               followup=False)
        if k == "stop_speaking":
            self._stop_speaking()
            return self._end_session()
        if k == "end":
            self._stop_speaking()
            return self._end_session()
        if k == "progress":
            return self._progress()
        if k == "cancel_task":
            return self._ask("確定要取消正在進行的工作嗎？", self._cancel_task, art="homePower")
        if k == "device":
            return self._device(a)
        if k == "device_status":
            return self._device_status(a)
        if k == "all_off":
            return self._ask("確定要關閉所有家電嗎？", self._all_off)
        if k == "alarm":
            return self._set_alarm(a)
        if k == "alarm_need_time":
            return self._reply("要設定幾點呢？")
        if k == "alarm_cancel":
            return self._cancel_alarms()
        if k == "alarm_list":
            return self._list_alarms()
        if k == "places":
            return self._places(a.get("keyword") or "", a.get("place"))
        if k == "weather":
            return self._weather(a.get("place") or self.settings["city"], a.get("day", 0))
        if k == "report":
            return self._start_report(a["topic"])
        if k == "report_need_topic":
            return self._reply("要做什麼主題的研究報告呢？")
        if k == "report_open":
            return self._open_report()
        if k == "minutes":
            return self._minutes()
        self._end_session()

    # 家電（模擬）
    def _device(self, a: dict, retrying: bool = False):
        self._show({"kind": "thinking", "text": (self.overlay or {}).get("text", "")})

        def work():
            time.sleep(0.5)                   # 模擬設備回應時間
            return self.home.apply(a["kind"], a.get("room"), a["action"], a.get("value"))

        def ok(result):
            d = result.device
            self.last_device = (d["kind"], d["room"])
            self._reply(f"好的，{result.changed}。", {"kind": "device", "card": Home.card(d), "result": "設定完成", "ok": True})

        def failed(message):
            if "無法連線" in message:
                art = "acOffline" if a["kind"] == "ac" else "homePower"
                self._fail(message, "要再試一次嗎？", lambda: self._device(a, True), art=art)
            else:
                self._reply(f"{message}。")
        self._run(work, ok, failed)

    def _device_status(self, a: dict):
        d = self.home.find(a["kind"], a.get("room"))
        if d is None:
            return self._reply("找不到這個設備。")
        name = Home.name(d)
        if not d.get("power"):
            text = f"{name}目前是關著的。"
        elif d["kind"] == "ac":
            card = Home.card(d)
            text = f"{name}開著，設定 {d['temp']} 度，{card['mode']}。"
        else:
            text = f"{name}開著。"
        self.last_device = (d["kind"], d["room"])
        self._reply(text, {"kind": "device", "card": Home.card(d), "result": "目前狀態", "ok": False})

    def _all_off(self):
        try:
            turned = self.home.all_off()
        except DeviceError as e:
            return self._fail(str(e), "要再試一次嗎？", self._all_off, art="homePower")
        self._reply("好的，已經關閉所有家電。", {"kind": "done", "title": "已關閉所有家電",
                                                "value": f"{len(turned)} 台", "sub": "原本開著的家電", "icon": "homePower"})

    # 鬧鐘、提醒
    def _set_alarm(self, a: dict):
        at = a["at"]
        item = self.alarms.add(at, a.get("label", ""), a.get("kind", "alarm"))
        when = timeparse.spoken(at, relative=a.get("relative", False))
        day = timeparse.day_word(at, datetime.now()) + timeparse.period_word(at.hour)
        if item["kind"] == "reminder":
            text = f"好的，{when}提醒你{item['label'] if item['label'] != '提醒' else ''}。"
            title = "提醒已設定"
        else:
            text = f"鬧鐘已設定，{when}叫你{item['label']}。"
            title = "鬧鐘已設定"
        self._reply(text, {"kind": "done", "title": title, "value": at.strftime("%H:%M"),
                           "sub": day if item["kind"] == "alarm" else f"{day}・{item['label']}", "icon": "alarm"})

    def _cancel_alarms(self):
        items = self.alarms.upcoming()
        if not items:
            return self._reply("目前沒有設定任何鬧鐘或提醒。")

        def clear():
            n = self.alarms.clear()
            self._reply(f"好的，已經取消 {n} 個鬧鐘和提醒。")
        if len(items) == 1:
            return clear()
        self._ask(f"確定要取消全部 {len(items)} 個鬧鐘和提醒嗎？", clear, art="homePower")

    def _list_alarms(self):
        items = self.alarms.upcoming()
        if not items:
            return self._reply("目前沒有設定任何鬧鐘或提醒。")
        now = datetime.now()
        parts = [f"{timeparse.spoken(Alarms.when(i), now)}{i['label'] if i['label'] != '提醒' else '的提醒'}" for i in items[:3]]
        more = f"，還有另外 {len(items) - 3} 個" if len(items) > 3 else ""
        self._reply(f"你有 {len(items)} 個鬧鐘和提醒：{'、'.join(parts)}{more}。")

    def _alarm_due(self, item: dict):
        at = Alarms.when(item)
        if item["kind"] == "reminder":
            self.session = True
            self._stop_speaking()
            self._chime()
            return self._reply(f"提醒你：{item['label']}。", {"kind": "done", "title": "提醒", "value": at.strftime("%H:%M"),
                                                               "sub": item["label"], "icon": "bell"})
        self.ringing = item
        self.ring_started = time.monotonic()
        self.awaiting = "ring"
        self._stop_speaking()
        self._show({"kind": "ring", "title": "鬧鐘時間到", "value": at.strftime("%H:%M"), "sub": item["label"] or "鬧鐘"})
        self._ring_tick()
        self.ring_timer.start(1600)

    def _ring_tick(self):
        if self.ringing is None:
            return
        if time.monotonic() - self.ring_started > 60:       # 響一分鐘沒人理就停
            return self._stop_ring(silent=True)
        rate, parts = 44100, []
        for freq in (880, 1320, 880, 1320):
            t = np.arange(int(rate * 0.12)) / rate
            parts.append(0.3 * np.sin(2 * np.pi * freq * t) * np.minimum(1, np.minimum(t, 0.12 - t) * 80))
            parts.append(np.zeros(int(rate * 0.05)))
        self.player.play(np.concatenate(parts).astype(np.float32), rate)

    def _stop_ring(self, silent: bool = False):
        self.ring_timer.stop()
        self.ringing = None
        if self.awaiting == "ring":
            self.awaiting = None
        self.player.stop()
        if (self.overlay or {}).get("kind") == "ring":
            self.overlay = None
        if silent:
            self._push()
        else:
            self.session = True
            self._reply("好的，鬧鐘已關閉。", followup=False)

    def _snooze(self):
        item = self.ringing
        self._stop_ring(silent=True)
        if item:
            self.alarms.snooze(item, 5)
        self.session = True
        self._reply("好的，五分鐘後再叫你。", followup=False)

    # 天氣
    def _weather(self, place: str, day: int):
        self.followup_timer.stop()
        self.tool_title = "正在查詢天氣"
        self._show({"kind": "thinking", "text": (self.overlay or {}).get("text", "")})
        self.tool_timer.start(800)

        def ok(r):
            self.tool_timer.stop()
            self._reply(r["spoken"], {"kind": "info", "card": r["card"], "text": r["summary"]})

        def failed(message):
            self.tool_timer.stop()
            self._fail("暫時查不到天氣", "要再試一次嗎？", lambda: self._weather(place, day), art="cloud")
            self._log(f"天氣查詢失敗：{message}")
        self._run(weather.report, ok, failed, place, day)

    # 附近美食
    def _places(self, keyword: str, place: str | None):
        self.followup_timer.stop()
        self.tool_title = "正在找附近的店家"
        self._show({"kind": "thinking", "text": (self.overlay or {}).get("text", "")})
        self.tool_timer.start(800)
        self.places_seq = seq = getattr(self, "places_seq", 0) + 1
        self.places_busy = True

        def search(loc, note=""):
            if seq == self.places_seq:          # 等位置的時候又問了一次：只做新的那次
                self._run(places.find, lambda r: ok(r, note), failed, keyword, place, loc, self.settings["city"])

        def ok(r, note):
            if seq != self.places_seq:
                return
            self.places_busy = False
            self.tool_timer.stop()
            out = places.present(r, note)
            self._reply(out["text"], out["overlay"], spoken=out["spoken"])
            if out["overlay"]["kind"] == "list":
                self._list_timer().start(LIST_SECONDS * 1000)

        def failed(message):
            if seq != self.places_seq:
                return
            self.places_busy = False
            self.tool_timer.stop()
            self._log(f"附近美食查詢失敗：{message}")
            if message.startswith("找不到"):
                return self._reply(f"{message}，可以換個說法再試一次。")
            self._fail("暫時查不到店家", "要再試一次嗎？", lambda: self._places(keyword, place), art="dish")
        if place:
            search(None)
        else:
            self._locate(search)

    def _list_timer(self):
        if not hasattr(self, "list_timer"):
            self.list_timer = QTimer(self, singleShot=True)
            self.list_timer.timeout.connect(self._list_expire)
        return self.list_timer

    def _list_expire(self):
        if (self.overlay or {}).get("kind") != "list":
            return
        if self.session:
            self.list_timer.start(60_000)       # 還在對話中：晚點再收
        else:
            self._show(None)

    # 研究報告、會議紀錄
    def _task_signals(self, task, done_title: str, icon: str):
        task.progress.connect(self._on_task_progress)

        def finished(path, title, summary):
            self.task = None
            self.last_report = path
            self.session = True
            spoken, sub = self._report_saved()
            self._reply(f"{summary}，{spoken}說「打開報告」就能查看。",
                        {"kind": "done", "title": done_title, "value": title, "sub": sub, "icon": icon})

        def failed(message):
            self.task = None
            self.session = True
            self._fail(f"{done_title.replace('已完成', '').replace('已整理', '')}沒有完成", message[:20] or "要再試一次嗎？",
                       art="refresh")
            self._log(f"任務失敗：{message}")
        task.finished_ok.connect(finished)
        task.failed.connect(failed)
        self.task = task
        task.start()

    def _on_task_progress(self, percent: int, step: str):
        if (self.overlay or {}).get("kind") == "progress":
            self._show({**self.overlay, "percent": percent, "text": step})

    def _progress(self):
        if self.task is None:
            return self._reply("目前沒有正在進行的工作。")
        if isinstance(self.task, ReportTask):
            self._reply(f"目前完成百分之{timeparse.cn(self.task.percent)}，{self.task.step}。",
                        {"kind": "progress", "title": "正在製作研究報告", "percent": self.task.percent, "text": self.task.step},
                        followup=False)
        else:
            self._reply("還在整理中，請稍等一下。", {"kind": "task", "title": "正在處理…", "text": "正在整理會議紀錄", "icon": "doc"},
                        followup=False)

    def _cancel_task(self):
        if self.task is not None:
            self.task.cancel()
            self.task = None
        if (self.overlay or {}).get("kind") == "progress":
            self.overlay = None
        self._reply("好的，已經取消。")

    def _start_report(self, topic: str):
        if self.task is not None:
            return self._progress()
        task = ReportTask(self.engine, topic, self.search if config.WEB_SEARCH else None, self, self._reports_dir())
        self._task_signals(task, "研究報告已完成", "report")
        self._reply(f"好的，開始製作「{topic}」的研究報告，大約需要一到兩分鐘，你可以先做別的事。",
                    {"kind": "progress", "title": "正在製作研究報告", "percent": 0, "text": "正在規劃報告大綱"}, followup=False)

    def _minutes(self):
        self._start_minutes(QApplication.clipboard().text())

    def _start_minutes(self, source: str):
        source = (source or "").strip()
        if len(source) < 30:
            return self._fail("剪貼簿裡沒有會議內容", "請先複製會議逐字稿或筆記，再說一次", None, art="refresh")
        if self.task is not None:
            return self._progress()
        task = MinutesTask(self.engine, source, self, self._reports_dir())
        self._task_signals(task, "會議紀錄已整理", "doc")
        self._show({"kind": "task", "title": "正在處理…", "text": "正在整理會議紀錄", "icon": "doc"})
        self._end_session()             # 整理期間不用一直開著麥克風；完成時會再開始一次對話

    def _open_report(self):
        path = self.last_report
        if not path or not os.path.exists(path):
            return self._reply("目前還沒有做好的報告。")
        try:
            os.startfile(path)
        except OSError:
            subprocess.Popen(["notepad.exe", path])
        self._reply("好的，已經打開報告。", followup=False)

    # ── 觸控 ────────────────────────────────────────────────────────
    def _on_web_action(self, data: dict):
        action, target = data.get("action"), data.get("target")
        if action == "tap":
            if self.awaiting in ("confirm", "error"):
                self._clear_pending()
            self.session = False
            self._go("home" if self.page == "standby" and target == "home" else target)
            self._end_session()
        elif action == "settings":
            self._open_settings(True)
        elif action == "confirm":
            self._stop_ring() if self.awaiting == "ring" else self._confirm()
        elif action == "cancel":
            self._snooze() if self.awaiting == "ring" else self._cancel()
        elif action == "retry":
            self._retry()
        elif action == "dismiss":
            if (self.overlay or {}).get("kind") == "progress":
                self._show(None)        # 報告在背景繼續做
            elif self.awaiting is None:
                if (self.overlay or {}).get("kind") == "list":
                    self.overlay = None         # 清單在對話結束後也會留著，關閉要另外清掉
                if getattr(self, "places_busy", False):
                    self.places_seq += 1        # 還在找附近的店：關掉就不要再跳出清單
                    self.places_busy = False
                    self.tool_timer.stop()
                self._stop_speaking()
                self._end_session()
        elif action == "talk":
            self._listen_now()
        elif action == "music":                 # 播放卡片回報狀態（或網頁剛連上時的 hello）
            if data.get("t") == "hello":
                self.music.hello(data)
            else:
                note = self.music.on_client(str(data.get("state") or ""), data)
                if note:
                    self.statusBar().showMessage(note, 8000)
        elif action == "volume":                # 播放卡片的大聲／小聲（桌面版調 Windows 音量）
            direction = str(data.get("dir") or "")
            if direction in ("up", "down", "mute", "unmute"):
                self._set_volume(direction)

    # ── 設定頁加上 JOBS 介面的選項 ──────────────────────────────────
    def _settings_tab(self):
        scroll = super()._settings_tab()
        lay = scroll.widget().layout()
        at = lay.count() - 1             # 最後是 stretch，加在它前面
        box = []
        box.append(self._section("Ssun JOBS 介面"))
        row = QHBoxLayout()
        row.addWidget(QLabel("天氣預設城市"))
        self.city_edit = QLineEdit(self.settings["city"])
        self.city_edit.editingFinished.connect(self._on_city)
        row.addWidget(self.city_edit, 1)
        box.append(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("主畫面閒置幾秒進入待機"))
        self.standby_spin = QSpinBox()
        self.standby_spin.setRange(10, 3600)
        self.standby_spin.setValue(int(self.settings["standby_after"]))
        self.standby_spin.valueChanged.connect(lambda v: self.settings.__setitem__("standby_after", v))
        row.addWidget(self.standby_spin)
        row.addStretch(1)
        box.append(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("喚醒後免喚醒時間（秒）"))
        self.window_spin = QSpinBox()
        self.window_spin.setRange(*WINDOW_RANGE)
        self.window_spin.setValue(int(self._window_seconds()))
        self.window_spin.setToolTip("叫醒我或我回答完後，這段時間內不用再叫名字就能接著說；時間到要重新呼喚。")
        self.window_spin.valueChanged.connect(lambda v: self.settings.__setitem__("conversation_seconds", v))
        row.addWidget(self.window_spin)
        row.addStretch(1)
        box.append(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("播放音樂、影片優先用"))
        self.platform_combo = QComboBox()
        for key, label in PLATFORM_CHOICES:
            self.platform_combo.addItem(label, key)
        self.platform_combo.setCurrentIndex(max(0, self.platform_combo.findData(self.settings["video_platform"])))
        self.platform_combo.setToolTip("找不到或不能播放時，會自動改用其他平台。")
        self.platform_combo.currentIndexChanged.connect(
            lambda _i: self.settings.__setitem__("video_platform", self.platform_combo.currentData()))
        row.addWidget(self.platform_combo)
        row.addStretch(1)
        box.append(row)
        self.full_check = QCheckBox("全螢幕顯示（下次開啟生效；按 Alt+F4 關閉）")
        self.full_check.setChecked(self.settings["fullscreen"])
        self.full_check.toggled.connect(lambda on: self.settings.__setitem__("fullscreen", on))
        box.append(self.full_check)
        self.offline_check = QCheckBox("模擬家電離線（展示「任務失敗」畫面）")
        self.offline_check.setChecked(self.settings["sim_offline"])
        self.offline_check.toggled.connect(self._on_sim_offline)
        box.append(self.offline_check)
        self.classic_check = QCheckBox("改用原本的對話視窗（下次開啟生效）")
        self.classic_check.setChecked(self.settings["ui"] == "classic")
        self.classic_check.toggled.connect(lambda on: self.settings.__setitem__("ui", "classic" if on else "jobs"))
        box.append(self.classic_check)
        row = QHBoxLayout()
        quit_btn = QPushButton("結束程式")
        quit_btn.clicked.connect(self.quit_app)
        row.addWidget(quit_btn)
        row.addStretch(1)
        box.append(row)
        box.append(self._hint("家電是模擬的，沒有連接實體設備。天氣資料來自 Open-Meteo，會送出城市的座標。"
                              "附近美食來自 OpenStreetMap，會送出搜尋位置的座標（有開 Windows 定位就用目前位置，沒有就用上面的城市）。"))
        for i, item in enumerate(box):
            if isinstance(item, QHBoxLayout):
                lay.insertLayout(at + i, item)
            else:
                lay.insertWidget(at + i, item)
        return scroll

    def _on_city(self):
        city = weather.normalize(self.city_edit.text()) or "高雄"
        self.city_edit.setText(city)
        self.settings["city"] = city
        self._refresh_weather()

    def _on_sim_offline(self, on: bool):
        self.settings["sim_offline"] = on
        if hasattr(self, "home"):
            self.home.offline = on
