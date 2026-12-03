"""播放音樂／影片（雲端版）：伺服器搜尋（YouTube／Bilibili／優酷，見 media.py），使用者的瀏覽器播放。

說明、觸發詞、參數沿用桌面版技能 skills/yt_music（SKILL.md、tool.json），模型判斷方式完全相同。
- 平台：設定 video_platform（auto／youtube／bilibili／youku）。auto：瀏覽器時區在中國大陸就先用優酷，其他地方先用 YouTube。
  偏好的平台搜尋失敗、找不到，或網頁回報全部不能播（例如不允許嵌入、YouTube 被擋）時，依序改用下一個平台並告訴使用者。
- 播放方式：設定 play_mode（auto／video／audio）。auto：手機、平板、Safari 用「只有聲音」（<audio>，切換 App、
  鎖定螢幕也會繼續播，有鎖定畫面控制），電腦用影片卡片。音訊由伺服器轉送（media.py 的 /api/media/<代碼>），
  解析失敗時網頁自己改用內嵌影片。
- 播放的分頁：有「音訊分頁」（正在收音的分頁）就送給它；沒有（只打字）就送給最後打字的分頁。
  之後的暫停、繼續、停止都送給實際在播的那個分頁（它重新連線時會回報 playing，伺服器就改送給新的連線）。
- 暫停的規則與桌面版相同：喚醒時自動暫停（"wake"），說完自動接著播；使用者自己說暫停（"user"）就不會自動接著播。
"""
import json
import re
import threading

from app.jobs.intents import clean
from app.paths import ROOT
from app.skills import _frontmatter

from . import media

SKILL_DIR = ROOT / "skills" / "yt_music"
MAX_SONG_SECONDS = 12 * 60
CANDIDATES = 5

# 音樂在播（或暫停中）時的固定說法：不經模型，直接停止／暫停／繼續
_NOUN = r"(?:音樂|音乐|影片|視頻|视频|歌曲|歌|mv|播放器|這首歌|这首歌|這首|这首)"
_STOP = re.compile(rf"(?:把|將|将)?{_NOUN}?(?:給我|给我)?(?:關閉|關掉|關起來|关闭|关掉|关起来|停止|停掉|停下來|停下来|停|"
                   rf"關了|关了|不要放了?|別放了?|别放了?|不要播了?|別播了?|别播了?|收起來|收起来)(?:播放)?{_NOUN}?(?:吧|了)?")
_PAUSE = re.compile(rf"(?:先|把|將|将)?{_NOUN}?(?:先)?(?:暫停|暂停)(?:一下|播放)?{_NOUN}?(?:一下)?")
_RESUME = re.compile(rf"(?:繼續|继续|接著|接着|恢復|恢复)(?:播放|放|播|聽|听)?{_NOUN}?(?:吧)?")
_BARE_STOP = {"停", "停止", "停掉", "關掉", "關閉", "关掉", "关闭", "別放了", "别放了", "不要放了", "不要播了", "夠了", "够了"}


def candidates(results: list[dict]) -> list[dict]:
    """像單曲的（有長度、30 秒～12 分鐘）排前面；某些影片不允許嵌入，所以多給幾個備用。"""
    songs = [r for r in results if r.get("duration") and 30 <= r["duration"] <= MAX_SONG_SECONDS]
    others = [r for r in results if r not in songs]
    return (songs + others)[:CANDIDATES]


def search(query: str, count: int = 10) -> list[dict]:
    """舊介面：只搜尋 YouTube。"""
    return media.search_youtube(query, count)


class CloudMusic:
    """介面同 app/skills.py 的 Skill：name、title、description、triggers、guide、parameters、problem、
    check()、triggered()、run()、call()。每個 Session 一份（播放狀態是每個人自己的）。"""

    def __init__(self, channel, account: int = 0, settings=None):
        meta, body = _frontmatter((SKILL_DIR / "SKILL.md").read_text("utf-8"))
        tool = json.loads((SKILL_DIR / "tool.json").read_text("utf-8"))
        self.name = meta.get("name") or "yt_music"
        self.title = meta.get("title") or "播放音樂／影片"
        self.description = meta.get("description", "")
        self.triggers = [t.strip().lower() for t in meta.get("triggers", "").replace("，", ",").replace("、", ",").split(",")
                         if t.strip()]
        self.guide = body.strip()
        self.parameters = tool["parameters"]
        self.problem = None
        self.channel, self.account, self.settings = channel, account, settings
        self.lock = threading.RLock()
        self.state = None            # None／"playing"／"paused"
        self.paused_by = None        # None／"wake"／"user"
        self.now = ""
        self.platform = ""
        self.query = ""
        self.order: list[str] = []   # 還沒試過的備用平台
        self.conn = None             # 實際在播的分頁（None：送給所有分頁）
        self.last_conn = None        # 最後打字的分頁
        self.clients: dict[int, dict] = {}     # 連線 → 瀏覽器的時區、語言、是不是手機
        self.last_client: dict = {}

    def check(self):
        try:
            import yt_dlp  # noqa: F401
            self.problem = None
        except ImportError:
            self.problem = "伺服器沒有安裝 yt-dlp"

    def triggered(self, text: str) -> bool:
        text = text.lower()
        return any(t in text for t in self.triggers)

    # ── 瀏覽器資訊、要送給哪個分頁 ─────────────────────────────────────
    def client_hello(self, conn_id: int, msg: dict):
        info = {"tz": str(msg.get("tz") or "")[:64], "lang": str(msg.get("lang") or "")[:32],
                "mobile": bool(msg.get("mobile")), "ios": bool(msg.get("ios")), "audio_first": bool(msg.get("audio_first"))}
        with self.lock:
            self.clients[conn_id] = info
            self.last_client = info

    def _conns(self) -> set:
        with self.channel.lock:
            return set(self.channel.conns)

    def _target(self):
        owner = self.channel.owner
        if owner is not None:
            return owner
        return self.last_conn if self.last_conn in self._conns() else None

    def _control_target(self):
        return self.conn if self.conn is not None and self.conn in self._conns() else self._target()

    def _client_info(self) -> dict:
        with self.lock:
            return self.clients.get(self._target()) or self.last_client or {}

    def _setting(self, key: str, choices, default: str = "auto") -> str:
        try:
            v = self.settings[key] if self.settings is not None else default
        except KeyError:
            v = default
        return v if v in choices else default

    def _mode(self) -> str:
        pref = self._setting("play_mode", media.PLAY_MODES)
        if pref in ("video", "audio"):
            return pref
        return "audio" if self._client_info().get("audio_first") else "video"

    # ── 模型判斷要用這個工具時（ChatWorker 的背景執行緒）─────────────────
    def run(self, arguments: dict):
        mode = str(arguments.get("mode") or "").strip()
        query = str(arguments.get("query") or "").strip()
        if mode == "stop":
            return "已停止播放。" if self.stop() else "目前沒有在播放音樂或影片。"
        if mode == "pause":
            return "已暫停，說「繼續播放」可以接著聽。" if self.pause("user") else "目前沒有在播放音樂或影片。"
        if mode == "resume":
            return "已繼續播放。" if self.resume("user") else "目前沒有暫停中的音樂或影片。"
        if mode not in ("song", "artist") or not query:
            return "沒有說要播放哪首歌、哪位歌手或哪個影片。"
        return self.play(query)

    def play(self, query: str) -> str:
        info = self._client_info()
        china = media.in_china(info.get("tz", ""), info.get("lang", ""))
        order = media.platform_order(self._setting("video_platform", media.CHOICES), china)
        notes, failed = [], 0
        for i, platform in enumerate(order):
            name = media.NAMES[platform]
            try:
                picks = candidates(media.search(platform, query, 10))
            except Exception:
                notes.append(f"{name} 搜尋失敗")
                failed += 1
                continue
            if not picks:
                notes.append(f"{name} 找不到")
                continue
            first_audio = None
            if platform == "youtube" and self._mode() == "audio":
                # 只播聲音（手機切到別的 App 也能繼續播）要伺服器拿得到音訊；YouTube 擋了機房 IP 時改用 Bilibili 的聲音
                if not media.youtube_audio_blocked():
                    first_audio = media.register(self.account, "youtube", picks[0].get("page") or "")
                if first_audio is None or not media.check_audio(first_audio, self.account):
                    alt = self._bilibili_audio(query)
                    if alt:
                        rest = [p for p in order[i + 1:] if p != "bilibili"]
                        with self.lock:
                            self.query, self.order = query, rest
                        self._send_play("bilibili", alt, "YouTube 不能只播聲音，改用 Bilibili（可以背景播放）")
                        return f"（YouTube 不能只播聲音，改用 Bilibili）正在用 Bilibili 播放：{alt[0]['title']}"
                    first_audio = None          # Bilibili 也不行：照樣用 YouTube（網頁會改用影片播放）
            with self.lock:
                self.query, self.order = query, order[i + 1:]
            note = "，".join(notes)
            self._send_play(platform, picks, f"{note}，改用 {name}" if note else "", first_audio)
            return (f"（{note}，改用 {name}）" if note else "") + f"正在用 {name} 播放：{picks[0]['title']}"
        if failed == len(order):
            return "搜尋影片失敗，可能是伺服器的網路被影音平台限制了，請稍後再試。"
        return f"在 YouTube、Bilibili、優酷都找不到「{query}」。"

    def _bilibili_audio(self, query: str) -> list[dict]:
        """YouTube 拿不到聲音時：Bilibili 搜同一首，第一個要真的拿得到音訊才用。"""
        try:
            picks = candidates(media.search("bilibili", query, 10))
        except Exception:
            return []
        if not picks:
            return []
        url = media.register(self.account, "bilibili", picks[0].get("page") or "")
        if url is None or not media.check_audio(url, self.account):
            return []
        picks[0] = {**picks[0], "_audio": url}          # 已經解析好的代碼，送出時沿用
        return picks

    def _send_play(self, platform: str, picks: list[dict], note: str = "", first_audio: str | None = None):
        mode = self._mode()
        items = []
        for n, p in enumerate(picks):
            item = {k: p.get(k) for k in ("id", "title", "duration", "thumb", "embed", "page")}
            ready = p.get("_audio") or (first_audio if n == 0 else None)
            item["audio"] = ready or media.register(self.account, platform, p.get("page") or "")
            items.append(item)
        with self.lock:
            target = self._target()
            self.state, self.paused_by, self.now = "playing", None, picks[0]["title"]
            self.platform, self.conn = platform, target
        self.channel.send_json({"t": "music", "op": "play", "title": picks[0]["title"], "platform": platform,
                                "platform_name": media.NAMES[platform], "mode": mode, "note": note, "items": items,
                                "candidates": [p["id"] for p in picks]}, to=target)
        if mode == "audio" and items[0]["audio"]:
            media.prefetch(items[0]["audio"], self.account)

    def _fallback(self, order: list[str], query: str, failed: str):
        """網頁回報這個平台的候選都不能播：改用下一個平台。"""
        for i, platform in enumerate(order):
            try:
                picks = candidates(media.search(platform, query, 10))
            except Exception:
                continue
            if picks:
                with self.lock:
                    self.query, self.order = query, order[i + 1:]
                self._send_play(platform, picks, f"{media.NAMES.get(failed, '原本的平台')} 不能播放，改用 {media.NAMES[platform]}")
                return
        self.channel.send_json({"t": "toast", "text": f"找不到可以在網頁播放的「{query}」，換一首試試看。", "ms": 6000},
                               to=self._target())

    # ── 固定說法（Session._handle 先問這裡）──────────────────────────────
    def quick(self, text: str) -> str | None:
        """音樂在播或暫停中時，「關閉影片」「停止播放」「暫停一下」「繼續播放」這類固定說法 → stop／pause／resume。"""
        if not self.playing():
            return None
        core = clean(text).lower()
        if not core or len(core) > 12:
            return None
        noun = bool(re.search(_NOUN, core)) or "播放" in core
        if _PAUSE.fullmatch(core):
            return "pause"
        if _RESUME.fullmatch(core) and self.paused_by is not None:
            return "resume"
        if _STOP.fullmatch(core) and (noun or core in _BARE_STOP):
            return "stop"
        return None

    # ── 選用函式（Session 用 skills.each(...) 呼叫）──────────────────────
    def call(self, hook: str, *args):
        fn = {"stop": self.stop, "pause": self.pause, "resume": self.resume,
              "playing": self.playing, "speech_hint": self.speech_hint}.get(hook)
        return fn(*args) if fn else None

    def playing(self) -> bool:
        return self.state is not None

    def speech_hint(self) -> str:
        return "停止播放、關閉影片、暫停一下、繼續播放" if self.playing() else ""

    def stop(self) -> bool:
        with self.lock:
            was = self.playing()
            if was:
                self.channel.send_json({"t": "music", "op": "stop"}, to=self._control_target())
            self.state, self.paused_by, self.order = None, None, []
            return was

    def pause(self, reason: str = "user") -> bool:
        with self.lock:
            if not self.playing():
                return False
            if self.paused_by is None:
                self.channel.send_json({"t": "music", "op": "pause"}, to=self._control_target())
            if self.paused_by is None or reason == "user":
                self.paused_by = reason
            self.state = "paused"
            return True

    def resume(self, reason: str = "user") -> bool:
        with self.lock:
            if not self.playing() or self.paused_by is None or (reason == "wake" and self.paused_by != "wake"):
                return False
            self.channel.send_json({"t": "music", "op": "resume"}, to=self._control_target())
            self.state, self.paused_by = "playing", None
            return True

    # ── 網頁回報（Session.on_client）────────────────────────────────────
    def on_client(self, state: str, conn_id: int | None = None, msg: dict | None = None) -> str | None:
        """瀏覽器回報播放器狀態；要提示使用者時回傳那句話。"""
        msg = msg or {}
        with self.lock:
            mine = conn_id is None or self.conn is None or self.conn == conn_id
            if state == "playing":
                if conn_id is not None:
                    self.conn = conn_id                 # 重新連線後回報：之後的控制改送給這個連線
                if self.paused_by == "wake":
                    return None                         # 晚到的回報（已經因為喚醒而暫停）
                title = str(msg.get("title") or "").strip()[:200]
                if title:
                    self.now = title
                if msg.get("platform") in media.PLATFORMS:
                    self.platform = msg["platform"]
                self.state, self.paused_by = "playing", None
            elif state == "paused":
                if mine and self.state is not None and self.paused_by is None:
                    self.state, self.paused_by = "paused", "user"     # 使用者在網頁或鎖定畫面按了暫停
            elif state in ("ended", "closed"):
                if mine:
                    self.state, self.paused_by, self.order = None, None, []
            elif state == "error":
                if not mine:
                    return None
                order, query, failed = self.order, self.query, self.platform
                self.state, self.paused_by, self.order = None, None, []
                if order and query:
                    threading.Thread(target=self._fallback, args=(order, query, failed), name="music-fallback",
                                     daemon=True).start()
                    return f"{media.NAMES.get(failed, '這個平台')} 的影片不能在網頁播放，改用 {media.NAMES[order[0]]} 試試看。"
                return f"「{self.now}」無法在網頁播放，換一首試試看。"
        return None

    def on_disconnect(self, conn_id: int):
        """分頁關了（或斷線）：在那個分頁播的音樂也停了（重新連線時網頁會再回報 playing）。"""
        with self.lock:
            self.clients.pop(conn_id, None)
            if self.last_conn == conn_id:
                self.last_conn = None
            if self.conn == conn_id:
                self.state, self.paused_by, self.conn = None, None, None

    def conn_lost(self, conn_id: int):
        """另一個分頁開始收音：原本的音訊分頁會自己停掉音樂。"""
        with self.lock:
            if self.conn == conn_id and self.state is not None:
                self.state, self.paused_by = None, None
