"""每個登入帳號一份 Session：沿用桌面版 JobsWindow（app/jobs/host.py）的全部流程，視窗不顯示。

和桌面版不同的地方都是覆寫「注入點」：
  - 模型、語音辨識、朗讀、搜尋：用所有帳號共用的引擎（engines.py）
  - 麥克風、喇叭、相機：瀏覽器（devices.py，經 WebSocket）
  - 設定、記憶、使用者、聲紋、家電、鬧鐘、報告：放在這個帳號自己的資料夾
  - 設定視窗：網頁設定頁呼叫 panel()／panel_apply()，裡面操作的是原本設定視窗的同一批元件與方法，
    所以規則（喚醒詞檢查、聲紋一致性、各種範圍）和桌面版完全一樣
  - 音量、剪貼簿、打開報告、裝置電池狀態：改成送指令給網頁
"""
import re
import shutil
import time
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from app.enroll_dialog import HINT_AFTER, MIN_CONSISTENCY, NEEDED
from app.jobs import intents
from app.jobs.host import JobsWindow
from app.profiles import SLOTS, Profiles
from app.skills import Skills
from app.store import Memory, Settings
from app.wake import WakeWorker, build_targets, consistency, split_words
from app.window import SENSITIVITY_NAMES

from .channel import Channel
from .devices import BROWSER_CAMERA, BROWSER_MIC, BROWSER_SPEAKER, NetCamera, NetMic, NetPlayer, NetRecorder
from .engines import TtsClient
from . import media
from .music import CloudMusic

NO_SKILLS_DIR = Path("__no_skills__")      # 不載入 skills/ 資料夾（那是桌面版在本機執行的腳本）
CHAT_KEEP = 200
SETTING_KEYS = ("system_prompt", "speak", "speed", "wake", "wake_sensitivity", "voice_threshold", "city",
                "standby_after", "conversation_seconds", "sim_offline", "fullscreen", "video_platform", "play_mode")
REPORT_FILE = re.compile(r"^[^/\\:*?\"<>|]+\.md$")
IDLE_CLOSE = 30 * 60       # 沒有任何分頁連著超過這麼久（而且沒有工作在跑）就收掉這個 Session
TEXT_WAIT = 120            # 等網頁送會議內容的最長秒數
LOC_FRESH = 600            # 瀏覽器給的位置多久內可以直接用（附近美食）
LOC_WAIT, LOC_ASK_WAIT = 8, 25      # 等瀏覽器回傳位置的秒數；瀏覽器正在問使用者要不要允許時多等一些
LOC_ERRORS = {"denied": "瀏覽器沒有允許取得位置", "insecure": "這個網址不是 HTTPS，瀏覽器不能取得位置",
              "unsupported": "這個瀏覽器不能取得位置", "unavailable": "目前取不到你的位置", "timeout": "取得位置逾時"}
GUEST_DONE = "免費體驗已經用完了，註冊帳號就能繼續使用。"


def reports_dir(folder: Path) -> Path:
    return folder / "reports"


def report_file(folder: Path, name: str) -> Path | None:
    """網頁要讀的報告檔：只允許這個帳號報告資料夾裡的 .md 檔。"""
    if not REPORT_FILE.match(name or "") or ".." in name:
        return None
    path = reports_dir(folder) / name
    return path if path.is_file() else None


def report_title(path: Path) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            first = f.readline().strip()
        return first[2:].strip() if first.startswith("# ") else path.stem
    except OSError:
        return path.stem


def list_reports(folder: Path) -> list[dict]:
    d = reports_dir(folder)
    if not d.is_dir():
        return []
    files = sorted(d.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"file": p.name, "title": report_title(p), "size": p.stat().st_size,
             "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))} for p in files]


class _BubbleRelay:
    def __init__(self, bubble, cid: int, session):
        self.bubble, self.cid, self.session = bubble, cid, session

    def set_text(self, text: str):
        self.bubble.set_text(text)
        self.session._chat_update(self.cid, text)


class _ChatRelay:
    """包住桌面版的對話紀錄元件：照常更新它，同時把每則訊息送給網頁的對話紀錄頁。"""

    def __init__(self, view, session):
        self.view, self.session = view, session

    def add_user(self, text: str, name: str | None = None):
        bubble = self.view.add_user(text, name)
        self.session._chat_add("user", name or "", text)
        return bubble

    def add_ai(self, text: str = ""):
        bubble = self.view.add_ai(text)
        return _BubbleRelay(bubble, self.session._chat_add("ai", "", text), self.session)

    def clear(self):
        self.view.clear()
        self.session._chat_clear()

    def __getattr__(self, name):
        return getattr(self.view, name)


class CloudSession(JobsWindow):
    def __init__(self, account_id: int, name: str, folder: Path, hub, channel: Channel):
        # 桌面版的建構過程就會呼叫被覆寫的方法，這些要先準備好
        self.account_id, self.account_name = account_id, name
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.hub, self.channel = hub, channel
        self.client_status = {"online": True, "battery": None, "charging": False}
        self.chat_log, self.chat_seq, self._chat_dirty = [], 0, {}
        self.enroll = None
        self.waiting_text, self.waiting_since = None, 0.0
        self.closed = False
        new_account = not (folder / "settings.json").exists()
        super().__init__()
        self.chat = _ChatRelay(self.chat, self)
        self._chat_timer = QTimer(self, singleShot=True)
        self._chat_timer.timeout.connect(self._flush_chat)
        self._panel_timer = QTimer(self, singleShot=True)
        self._panel_timer.timeout.connect(self._push_panel)
        self.statusBar().messageChanged.connect(self._toast)
        self.hub.changed.connect(self._sync_engines)
        if new_account:
            # 雲端試玩：新帳號預設開喚醒詞（麥克風本來就要使用者按「開始使用」並允許才會開）
            self.wake_check.setChecked(True)
        self._sync_engines()

    # ── 注入點：服務 ────────────────────────────────────────────────
    def _create_services(self):
        self.settings, self.memory = Settings(self.folder), Memory(self.folder)
        self.engine, self.whisper, self.search = self.hub.llm, self.hub.stt, self.hub.search
        self.skills = Skills(NO_SKILLS_DIR)         # 內建工具由 JobsWindow 加入；音樂改成雲端版
        self.music = CloudMusic(self.channel, self.account_id, self.settings)
        self.skills.add(self.music)
        self.recorder = NetRecorder(self)
        self.player = NetPlayer(self.channel, self)
        self.camera = NetCamera(self.channel, self)
        self.tts = TtsClient(self.hub.tts, self)
        self.devices = None
        self.mic, self.wake = NetMic(self), WakeWorker(self)
        self.wake.keywords_path = self.folder / "keywords.txt"
        self.profiles = Profiles(self.settings, self.folder)

    def _start_services(self):
        self.wake.start()
        self._run(self.skills.check, self._on_skills_checked, lambda m: self._log(f"技能檢查失敗：{m}"))
        self._sync_engines()

    def _sync_engines(self):
        if self.closed:
            return
        states = self.hub.states
        self.llm_state, self.stt_state, self.tts_state = states["llm"], states["stt"], states["tts"]
        self._update_status()

    # ── 注入點：資料位置、伺服器、音量、設定視窗 ─────────────────────────
    def _data_dir(self):
        return self.folder

    def _reports_dir(self):
        return reports_dir(self.folder)

    def _report_saved(self):
        return "已經存好了。", "已存到報告區（設定 → 報告）"

    def _make_server(self):
        return self.channel

    def _set_volume(self, direction: str, level: int | None = None):
        """網頁的總音量（0～100%）：有收音分頁就送給它，沒有（只打字）就送給所有分頁。"""
        msg = {"t": "volume", "dir": direction}
        if level is not None:
            msg["level"] = int(level)
        self.channel.send_json(msg, to="owner" if self.channel.has_owner else None)

    def _open_settings(self, on: bool = True):
        """說「打開設定」：開在正在說話的分頁（沒有收音分頁時，例如打字，就全部分頁）。"""
        self.channel.send_json({"t": "open" if on else "close", "what": "settings"},
                               to="owner" if self.channel.has_owner else None)

    def _log(self, message: str):
        super()._log(f"[{self.account_name}] {message}")

    # ── 注入點：位置（附近美食）────────────────────────────────────────
    def _locate(self, done):
        """向瀏覽器要使用者的位置（navigator.geolocation，要 HTTPS）：10 分鐘內拿過的直接用；
        拿不到（不允許、不支援、逾時）就 done(None, 原因)，改用設定的城市找。位置只放在記憶體，不存檔。"""
        loc = getattr(self, "client_loc", None)
        if loc and time.monotonic() - loc["at"] < LOC_FRESH:
            return done(loc, "")
        if self.channel.connected == 0:
            return done(None, "")
        if not hasattr(self, "_loc_timer"):
            self._loc_timer = QTimer(self, singleShot=True)
            self._loc_timer.timeout.connect(lambda: self._location_done(None, "等不到瀏覽器回傳位置"))
            self.loc_waiters = []
        self.loc_waiters.append(done)
        if not self._loc_timer.isActive():
            self.channel.send_json({"t": "need_location"}, to="owner" if self.channel.has_owner else None)
            self._loc_timer.start(LOC_WAIT * 1000)

    def _on_location(self, msg: dict):
        if msg.get("status") == "asking":          # 瀏覽器正在問使用者要不要允許：多等一下，畫面提示按「允許」
            if getattr(self, "loc_waiters", None):
                self._loc_timer.start(LOC_ASK_WAIT * 1000)
                self.tool_timer.stop()
                self._show({"kind": "task", "title": "需要你的位置", "text": "請在瀏覽器按「允許」取得位置", "icon": "pin"})
            return
        lat, lon, acc = msg.get("lat"), msg.get("lon"), msg.get("acc")
        if (isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180
                and (lat, lon) != (0, 0)):
            self.client_loc = {"lat": float(lat), "lon": float(lon), "at": time.monotonic(),
                               "acc": float(acc) if isinstance(acc, (int, float)) else None}
            return self._location_done(self.client_loc, "")       # 晚到的也記下來，下次直接用
        self._location_done(None, LOC_ERRORS.get(str(msg.get("error") or ""), "瀏覽器沒有提供位置"))

    def _location_done(self, loc, note: str):
        waiters, self.loc_waiters = getattr(self, "loc_waiters", []), []
        if hasattr(self, "_loc_timer"):
            self._loc_timer.stop()
        for done in waiters if not self.closed else []:
            done(loc, note)

    # ── 注入點：瀏覽器的裝置 ────────────────────────────────────────────
    def _refresh_devices(self):
        for box, device in ((self.mic_box, BROWSER_MIC if self.mic.connected else None),
                            (self.spk_box, BROWSER_SPEAKER), (self.cam_box, BROWSER_CAMERA)):
            box.blockSignals(True)
            box.clear()
            if device is not None:
                box.addItem(device.description(), device)
            box.setCurrentIndex(0 if device is not None else -1)
            box.blockSignals(False)
        self.cam_btn.setEnabled(True)
        self.player.set_device(BROWSER_SPEAKER)
        self._wake_setup()

    def _refresh_status(self):
        self.status_info = dict(self.client_status)     # 使用者自己裝置的網路、電池
        self._push()

    def _listen_now(self):
        if not self.mic.connected:
            self.statusBar().showMessage("請先按「開始使用」並允許使用麥克風。", 6000)
            return
        super()._listen_now()

    def _on_partial(self, samples):
        if self.hub.stt.has_idle:       # 語音辨識都在忙（很多人同時說話）：先不做即時字幕，讓說完的整句先辨識
            super()._on_partial(samples)

    def _on_woke(self, slot: int, key: str, score: float):
        self.camera.snap()              # 相機開著的話，先要一張最新的畫面給模型看
        super()._on_woke(slot, key, score)

    def _tick(self):
        """每秒：鬧鐘、錄聲紋的提示、等會議內容逾時（桌面版還會檢查網頁關了沒，雲端版不需要）。"""
        for item in self.alarms.due():
            self._alarm_due(item)
        self._enroll_tick()
        if self.waiting_text is not None and time.monotonic() - self.waiting_since > TEXT_WAIT:
            self.waiting_text = None
            self._fail("沒有收到會議內容", "請先複製會議逐字稿或筆記，再說一次", None, art="refresh")

    # ── 注入點：剪貼簿、打開報告 ──────────────────────────────────────
    def _minutes(self):
        if self.task is not None:
            return self._progress()
        self.waiting_text, self.waiting_since = self._start_minutes, time.monotonic()
        self._show({"kind": "task", "title": "正在處理…", "text": "正在取得會議內容", "icon": "doc"})
        self.channel.send_json({"t": "need_text", "for": "minutes"}, to="owner" if self.channel.has_owner else None)

    def _open_report(self):
        path = Path(self.last_report) if self.last_report else None
        if path is None or not path.exists():
            found = list_reports(self.folder)
            path = reports_dir(self.folder) / found[0]["file"] if found else None
        if path is None or not path.exists():
            return self._reply("目前還沒有做好的報告。")
        self.channel.send_json({"t": "open", "what": "report", "title": report_title(path),
                                "url": "/api/reports/" + urllib.parse.quote(path.name)})
        self._reply("好的，已經打開報告。", followup=False)

    # ── 對話紀錄、提示訊息 ──────────────────────────────────────────────
    def _chat_add(self, role: str, name: str, text: str) -> int:
        self.chat_seq += 1
        item = {"id": self.chat_seq, "role": role, "name": name or "", "text": text}
        self.chat_log.append(item)
        del self.chat_log[:-CHAT_KEEP]
        self.channel.send_json({"t": "chat", "op": "add", **item})
        return item["id"]

    def _chat_update(self, cid: int, text: str):
        for item in reversed(self.chat_log):
            if item["id"] == cid:
                item["text"] = text
                break
        self._chat_dirty[cid] = text
        if not self._chat_timer.isActive():     # 模型串流時每個字都會更新：合併成每 0.15 秒送一次
            self._chat_timer.start(150)

    def _flush_chat(self):
        for cid, text in self._chat_dirty.items():
            self.channel.send_json({"t": "chat", "op": "update", "id": cid, "text": text})
        self._chat_dirty.clear()

    def _chat_clear(self):
        self.chat_log.clear()
        self._chat_dirty.clear()
        self.channel.send_json({"t": "chat", "op": "clear"})

    def _toast(self, text: str):
        if text and "token/秒" not in text and not text.startswith("正在載入模型"):
            self.channel.send_json({"t": "toast", "text": text, "ms": 6000})

    # ── 免註冊體驗：訪客帳號只能對話幾次（次數記在帳號資料庫，重新整理、重開伺服器都不會重算）─────────
    accounts = None             # Sessions.get() 設定成帳號資料庫（cloud/accounts.py）

    def _handle(self, text: str, speaker=None):
        """每一句要處理的話（語音或打字）都會經過這裡；訪客先扣一次，用完了就請他註冊。"""
        if self.accounts is not None and not self._guest_free(text):
            turn = self.accounts.use_guest_turn(self.account_id)
            if turn is not None:
                ok, left = turn
                self.channel.send_json({"t": "guest", "guest": True, "remaining": left, "exhausted": not ok})
                if not ok:
                    self.session = True
                    self.followup_timer.stop()
                    self._clear_pending()
                    self.chat.add_user(text)
                    self._reply(GUEST_DONE, followup=False)
                    return
        super()._handle(text, speaker)

    def _guest_free(self, text: str) -> bool:
        """回答畫面上的確認（好／取消／再試一次）不算一次新的對話。"""
        if self.awaiting not in ("confirm", "error"):
            return False
        intent = intents.match(text, self._context())
        return intent is not None and intent.kind in ("confirm", "cancel", "retry")

    def _send(self, text: str, speaker: int | None = None) -> bool:
        """音樂／影片在播時「關閉影片」「停止播放」「暫停一下」「繼續播放」：不經模型直接處理（快，小模型也不會判斷錯）。"""
        mode = self.music.quick(text)
        if mode is None:
            return super()._send(text, speaker)
        name = self.profiles.items[speaker]["name"].strip() if speaker is not None else ""
        self.chat.add_user(text, name or None)
        self.history.append({"role": "user", "content": f"{name}：{text}" if name else text})
        self._reply(self.music.run({"mode": mode, "query": ""}), followup=False)
        return True

    # 設定頁要跟著更新的時機（說「記住…」、使用者或聲紋改了）
    def _refresh_memory(self):
        super()._refresh_memory()
        self._panel_soon()

    def _profile_changed(self):
        super()._profile_changed()
        self._panel_soon()

    def _panel_soon(self):
        if hasattr(self, "_panel_timer") and not self._panel_timer.isActive():
            self._panel_timer.start(300)

    def _push_panel(self):
        if not self.closed:
            self.channel.send_json({"t": "panel", "data": self.panel()})

    # ── 網頁送來的訊息（Qt 主執行緒）─────────────────────────────────────
    def on_client(self, conn_id: int, msg: dict):
        if self.closed:
            return
        t = msg.get("t")
        owner = self.channel.owner == conn_id
        if t == "action":
            if msg.get("action") == "settings":
                return              # 網頁點齒輪時自己已經打開設定頁，不必再叫其他分頁也打開
            self._on_web_action({"action": msg.get("action"), "target": msg.get("target")})
        elif t == "text":
            text = str(msg.get("text") or "").strip()[:2000]
            if text:
                self.music.last_conn = conn_id      # 沒有收音分頁時，音樂播在最後打字的分頁
                self.input.setText(text)
                self._send_typed()
        elif t == "mic":
            if msg.get("on"):
                if self.channel.owner not in (None, conn_id):
                    self.player.owner_gone()        # 換成另一個分頁收音播放
                    self.music.conn_lost(self.channel.owner)    # 舊分頁收到 owner:false 會自己把音樂停掉
                self.channel.set_owner(conn_id)
                self._mic_changed(True)
            elif owner:
                self.channel.set_owner(None)
                self._mic_changed(False)
        elif t == "played" and owner:
            self.player.on_played(int(msg.get("id") or 0))
        elif t == "idle" and owner:
            self.player.on_idle(int(msg.get("last") or 0))
        elif t == "status":
            battery = msg.get("battery")
            self.client_status = {"online": bool(msg.get("online", True)),
                                  "battery": int(battery) if isinstance(battery, (int, float)) else None,
                                  "charging": bool(msg.get("charging"))}
            self._refresh_status()
        elif t == "camera":
            self.camera.client_state(bool(msg.get("on")))
            self._set_camera_badge(self.camera.active)
            self._update_status()
            self._panel_soon()
        elif t == "clipboard":
            callback, self.waiting_text = self.waiting_text, None
            if callback is not None:
                callback(str(msg.get("text") or "")[:20000])
        elif t == "music":
            note = self.music.on_client(str(msg.get("state") or ""), conn_id, msg)
            if note:
                self.statusBar().showMessage(note, 8000)
        elif t == "hello":
            self.music.client_hello(conn_id, msg)   # 時區、語言、是不是手機：決定影音平台與播放方式
        elif t == "location":
            self._on_location(msg)

    def on_disconnect(self, conn_id: int, was_owner: bool):
        if not self.closed:
            self.music.on_disconnect(conn_id)       # 播音樂的分頁關了：音樂也跟著停了
        if not self.closed and was_owner:
            self._mic_changed(False)

    def _mic_changed(self, on: bool):
        if not on:
            self.player.owner_gone()                # 只關麥克風時音樂照樣在那個分頁播（長駐），不用停
            if self.enroll is not None:
                self._enroll_end(False)
        self.mic.connected = on
        self._refresh_devices()
        self._panel_soon()

    # ── 設定頁（GET／POST /api/panel）──────────────────────────────────
    def panel(self) -> dict:
        errors = self._wake_refresh() if self.wake.lexicon is not None else {}
        settings = {k: self.settings[k] for k in SETTING_KEYS}
        settings["default_prompt"] = Settings.DEFAULTS["system_prompt"]
        profiles = [{"slot": i, "enabled": p["enabled"], "name": p["name"], "info": p["info"],
                     "wake_words": p["wake_words"], "voice": self.profiles.describe_voice(i),
                     "has_voice": self.profiles.voice(i) is not None, "summary": self.profiles.summary(i),
                     "error": errors.get(i, "")} for i, p in enumerate(self.profiles.items)]
        return {"user": self.account_name, "settings": settings,
                "sensitivity_names": {str(k): v for k, v in SENSITIVITY_NAMES.items()},
                "profiles": profiles, "slot": self.slot, "wake_hint": self.wake_hint.text(),
                "memory": list(self.memory.items), "info": self.info.text(), "voice_status": self._voice_status(),
                "camera": {"active": self.camera.active}, "mic": {"connected": self.mic.connected},
                "enroll": self._enroll_public(), "reports": list_reports(self.folder)}

    def panel_apply(self, data: dict) -> dict:
        try:
            error = self._panel_op(str(data.get("op") or ""), data) or ""
        except (KeyError, TypeError, ValueError) as e:
            error = f"參數不正確：{e}"
        snapshot = self.panel()
        if not error:
            self.channel.send_json({"t": "panel", "data": snapshot})     # 同帳號的其他分頁也更新
        return {"ok": not error, "error": error, "panel": snapshot}

    def _panel_op(self, op: str, d: dict) -> str:
        if op == "settings":
            self._apply_settings(d.get("values") or {})
        elif op == "profile":
            return self._apply_profile(d)
        elif op == "profile_clear":
            self._select_slot(int(d["slot"]))
            label = self.profiles.label(self.slot)
            self.profiles.clear(self.slot)
            self._profile_select(self.slot)
            self._profile_changed()
            self.statusBar().showMessage(f"已清除「{label}」。", 5000)
        elif op == "voice_delete":
            self._select_slot(int(d["slot"]))
            self.profiles.clear_voice(self.slot)
            self._profile_changed()
        elif op == "enroll_start":
            self._select_slot(int(d["slot"]))
            return self._enroll_start()
        elif op == "enroll_redo":
            return self._enroll_redo()
        elif op == "enroll_save":
            return self._enroll_end(True)
        elif op == "enroll_cancel":
            return self._enroll_end(False)
        elif op == "memory_add":
            text = str(d.get("text") or "").strip()[:300]
            if not text:
                return "請輸入要記住的內容。"
            self.memory.add(text)
            self._refresh_memory()
        elif op == "memory_remove":
            self.memory.remove(int(d["index"]))
            self._refresh_memory()
        elif op == "new_chat":
            self._new_chat()
        elif op == "camera":
            if bool(d.get("on")) != self.camera.active:
                if not self.channel.has_owner:
                    return "請先按「開始使用」，相機要在收音的那個分頁開啟。"
                self.cam_box.setCurrentIndex(0)
                self._toggle_camera()
        elif op == "speaker_test":
            self._test_speaker()
        elif op == "report_delete":
            path = report_file(self.folder, str(d.get("file") or ""))
            if path is None:
                return "找不到這份報告。"
            path.unlink()
        else:
            return f"不認得的操作：{op}"
        return ""

    def _apply_settings(self, values: dict):
        """用原本設定視窗的元件改設定：會觸發和桌面版相同的處理（存檔、重設喚醒詞偵測……）。"""
        for key, v in values.items():
            if key == "system_prompt":
                text = str(v).strip()
                if text:
                    self.prompt_edit.setPlainText(text[:4000])
                    self._apply_prompt()
                else:
                    self._reset_prompt()
            elif key == "speak":
                self.speak.setChecked(bool(v))
            elif key == "speed":
                self.speed.setValue(round(min(1.5, max(0.7, float(v))) * 100))
            elif key == "wake":
                self.wake_check.setChecked(bool(v))
            elif key == "wake_sensitivity":
                self.sensitivity.setValue(min(5, max(1, int(v))))
            elif key == "voice_threshold":
                self.strictness.setValue(round(min(0.8, max(0.3, float(v))) * 100))
            elif key == "city":
                self.city_edit.setText(str(v)[:20])
                self._on_city()
            elif key == "standby_after":
                self.standby_spin.setValue(int(v))
            elif key in ("conversation_seconds", "followup_seconds"):     # followup_seconds：舊名稱，照樣接受
                self.window_spin.setValue(int(v))
            elif key == "sim_offline":
                self.offline_check.setChecked(bool(v))
            elif key == "fullscreen":
                self.settings["fullscreen"] = bool(v)
            elif key == "video_platform":
                if v in media.CHOICES:              # auto／youtube／bilibili／youku
                    self.settings["video_platform"] = v
            elif key == "play_mode":
                if v in media.PLAY_MODES:           # auto／video／audio
                    self.settings["play_mode"] = v

    def _select_slot(self, slot: int):
        if not 0 <= slot < SLOTS:
            raise ValueError("使用者編號超出範圍")
        if self.slot != slot or self.profile_list.currentRow() != slot:
            self.profile_list.setCurrentRow(slot)
            self._profile_select(slot)

    def _apply_profile(self, d: dict) -> str:
        self._select_slot(int(d["slot"]))
        slot, error = self.slot, ""
        if "name" in d or "info" in d:
            if "name" in d:
                self.p_name.setText(str(d["name"]).strip()[:40])
            if "info" in d:
                self.p_info.blockSignals(True)
                self.p_info.setPlainText(str(d["info"]).strip()[:500])
                self.p_info.blockSignals(False)
            self._profile_save_text()
        if "wake_words" in d:
            want = "、".join(split_words(str(d["wake_words"])))
            self.p_words.setText(want)
            self._profile_apply_words()
            if self.profiles.items[slot]["wake_words"] != want:
                error = self.wake_hint.text().replace("⚠", "").strip() or "這個喚醒詞不能用。"
        if "enabled" in d and bool(d["enabled"]) != self.profiles.items[slot]["enabled"]:
            self.p_enabled.setChecked(bool(d["enabled"]))
            if bool(d["enabled"]) != self.profiles.items[slot]["enabled"]:
                error = error or self.wake_hint.text().replace("⚠", "").strip()
        self._refresh_profile_list()
        return error

    # ── 錄聲紋（網頁版，規則同 app/enroll_dialog.py）───────────────────────
    def _enroll_start(self) -> str:
        slot = self.slot
        words = split_words(self.profiles.items[slot]["wake_words"])
        if self.wake_state != "就緒" or self.wake.lexicon is None:
            return "喚醒詞模型還在載入，請稍等一下。"
        if not words:
            return "請先設定這位使用者的喚醒詞。"
        if not self.mic.connected:
            return "請先按「開始使用」並允許使用麥克風。"
        keywords, targets, errors = build_targets(self.wake.lexicon, [(slot, self.profiles.items[slot]["wake_words"], None)])
        if errors:
            return errors[slot]
        if self.enroll is not None:
            self._enroll_end(False)
        self._stop_speaking()
        self.enrolling = True
        self.wake.set_targets(keywords, targets, self.sensitivity.value())     # 只聽這一位的喚醒詞
        self._wake_setup()
        if not self.mic.active:
            self.enrolling = False
            self._wake_refresh()
            self._wake_setup()
            return "麥克風沒有開啟。"
        self.enroll = {"slot": slot, "word": words[0], "samples": [], "last": time.monotonic(),
                       "state": "listening", "message": ""}
        self.wake.enrolled.connect(self._on_enroll_sample)
        self._enroll_message(f"請在安靜的地方，用平常的音量說「{words[0]}」，每說一次停一下，總共 {NEEDED} 次。")
        return ""

    def _on_enroll_sample(self, embedding):
        e = self.enroll
        if e is None or len(e["samples"]) >= NEEDED:
            return
        e["samples"].append(embedding)
        e["last"] = time.monotonic()
        left = NEEDED - len(e["samples"])
        if left:
            self._enroll_message(f"聽到了！請再說一次（還要 {left} 次）。")
        elif consistency(e["samples"]) < MIN_CONSISTENCY:
            self._enroll_message("這幾次的聲音差異太大，可能錄到別人說話或雜音，請按「重錄」。")
        else:
            self._enroll_message("錄好了，按「儲存」完成。")

    def _enroll_can_save(self) -> bool:
        e = self.enroll
        return bool(e) and len(e["samples"]) >= NEEDED and consistency(e["samples"]) >= MIN_CONSISTENCY

    def _enroll_public(self) -> dict | None:
        e = self.enroll
        if e is None:
            return None
        return {"state": e["state"], "slot": e["slot"], "word": e["word"], "count": len(e["samples"]),
                "needed": NEEDED, "message": e["message"], "can_save": self._enroll_can_save()}

    def _enroll_message(self, message: str):
        e = self.enroll
        e["message"] = message
        e["state"] = "ready" if len(e["samples"]) >= NEEDED else "listening"
        self.channel.send_json({"t": "enroll", **self._enroll_public()})

    def _enroll_redo(self) -> str:
        if self.enroll is None:
            return "目前沒有在錄聲紋。"
        self.enroll["samples"] = []
        self.enroll["last"] = time.monotonic()
        self._enroll_message(f"請說「{self.enroll['word']}」。")
        return ""

    def _enroll_tick(self):
        e = self.enroll
        if e is not None and len(e["samples"]) < NEEDED and time.monotonic() - e["last"] > HINT_AFTER:
            e["last"] = time.monotonic()
            self._enroll_message(f"還沒聽到「{e['word']}」。請靠近麥克風、說清楚一點；"
                                 "音量條不會動的話，請到「裝置」換一支麥克風。")

    def _enroll_end(self, save: bool) -> str:
        e = self.enroll
        if e is None:
            return "目前沒有在錄聲紋。"
        if save and not self._enroll_can_save():
            return "還沒錄好，不能儲存。"
        try:
            self.wake.enrolled.disconnect(self._on_enroll_sample)
        except (RuntimeError, TypeError):
            pass
        self.enroll = None
        self.enrolling = False
        if save:
            self.profiles.set_voice(e["slot"], e["samples"], e["word"])
            self.statusBar().showMessage(f"{self.profiles.label(e['slot'])} 的聲紋已儲存。", 8000)
        self.channel.send_json({"t": "enroll", "state": "saved" if save else "cancelled", "slot": e["slot"],
                                "word": e["word"], "count": len(e["samples"]), "needed": NEEDED,
                                "message": "聲紋已儲存。" if save else "已取消錄製。", "can_save": False})
        self._profile_changed()
        self._wake_setup()
        return ""

    # ── 結束 ────────────────────────────────────────────────────────
    def close_session(self):
        """只收掉這個帳號的東西；共用的引擎不動。"""
        if self.closed:
            return
        self.closed = True
        for t in self.timers + [self.idle_timer, self.followup_timer, self.pending_timer, self.ring_timer,
                                self.tool_timer, self._chat_timer, self._panel_timer]:
            t.stop()
        for name in ("_loc_timer", "list_timer"):       # 附近美食：等位置、清單自動收掉
            if hasattr(self, name):
                getattr(self, name).stop()
        self.loc_waiters = []
        self._cancel_chat()
        if self.task is not None:
            self.task.cancel()
            self.task.wait(3000)
        self.music.stop()
        self.mic.stop()
        self.wake.shutdown()
        self.wake.wait(3000)
        self.player.stop()
        self.tts.shutdown()
        for task in list(self.tasks):
            task.wait(5000)
        self.deleteLater()

    def closeEvent(self, event):
        self.close_session()
        event.accept()


class Sessions(QObject):
    """帳號 → Session。只在 Qt 主執行緒使用。"""

    def __init__(self, hub, root: Path, accounts=None):
        super().__init__()
        self.hub, self.root = hub, root
        self.accounts = accounts            # 帳號資料庫：訪客的對話次數、清除過期的訪客帳號
        self.items: dict[int, CloudSession] = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._reap)
        self.timer.start(60_000)

    def get(self, account_id: int, name: str) -> CloudSession:
        s = self.items.get(account_id)
        if s is None or s.closed:
            s = CloudSession(account_id, name, self.root / str(account_id), self.hub, Channel())
            s.accounts = self.accounts
            self.items[account_id] = s
        return s

    def peek(self, account_id: int) -> CloudSession | None:
        s = self.items.get(account_id)
        return None if s is None or s.closed else s

    def _reap(self):
        now = time.monotonic()
        for account_id, s in list(self.items.items()):
            if s.channel.connected == 0 and s.task is None and now - s.channel.last_seen > IDLE_CLOSE:
                s.close_session()
                del self.items[account_id]
        self._purge_guests()

    def _purge_guests(self):
        """免註冊體驗的帳號過期（24 小時，或已經登出）：收掉 Session、刪除資料夾，再刪除帳號。"""
        if self.accounts is None:
            return
        for account_id in self.accounts.expired_guests():
            s = self.items.pop(account_id, None)
            if s is not None and not s.closed:
                s.channel.send_json({"t": "bye", "reason": "expired"})
                s.close_session()
            folder = self.root / str(account_id)
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists():             # 檔案還被占用就下一輪再試，帳號先留著（已經不能登入）
                self.accounts.delete_user(account_id)

    def close_all(self):
        for s in self.items.values():
            s.close_session()
        self.items.clear()
