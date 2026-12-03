"""播放音樂／影片（桌面版 Ssun JOBS）：程式自己搜尋（app/media.py），在 JOBS 畫面裡用內嵌播放器播放。

和雲端版一樣（cloud/music.py）：網頁的播放卡片是同一個 web/cloud-media.js，YouTube／Bilibili 內嵌影片，
右上角 × 關閉，自動播放（Edge 用 --autoplay-policy 開啟，見 browser.py）。不需要另外裝 Python、yt-dlp、ffplay。
- 說明、觸發詞、參數沿用 skills/yt_music（SKILL.md、tool.json），模型判斷方式不變；這個工具會取代那個資料夾技能。
- 平台：設定 video_platform（auto／youtube／bilibili）。auto：電腦時區在中國大陸就先用 Bilibili，其他地方先用 YouTube。
  搜尋失敗、找不到，或網頁回報候選都不能播時，改用另一個平台。
- 不用優酷：優酷的內嵌播放器不支援 Edge（只顯示「浏览器版本太低」），設定成優酷時也當成「自動」。
- 暫停：喚醒時自動暫停（"wake"），說完自動接著播；使用者自己說暫停（"user"）就不會自動接著播。
- 送給網頁：SSE 的 event: music（op＝play／pause／resume／stop）；網頁回報：/api/action 的 action＝music（state＝
  playing／paused／ended／closed／error，或 t＝hello 帶時區）。格式同 cloud/PROTOCOL.md 的 music。
"""
import json
import re
import threading
import time

from .. import media, paths
from ..paths import ROOT
from ..skills import _frontmatter
from .intents import clean

SKILL_DIR = ROOT / "skills" / "yt_music"
PLATFORMS = ("youtube", "bilibili")      # 桌面版用的平台（優酷的內嵌播放器在 Edge 不能播）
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


def quick_mode(text: str, paused: bool) -> str | None:
    """音樂在播或暫停中時說的「關閉影片」「停止播放」「暫停一下」「繼續播放」→ "stop"／"pause"／"resume"，其他回傳 None。"""
    core = clean(text).lower()
    if not core or len(core) > 12:
        return None
    noun = bool(re.search(_NOUN, core)) or "播放" in core
    if _PAUSE.fullmatch(core):
        return "pause"
    if _RESUME.fullmatch(core) and paused:
        return "resume"
    if _STOP.fullmatch(core) and (noun or core in _BARE_STOP):
        return "stop"
    return None


def _log(message: str):
    """搜尋失敗的原因記到 data/app.log（模型只會說「播放失敗」，在別台電腦上才查得到原因）。"""
    try:
        with open(paths.DATA / "app.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  音樂：{message.strip()}\n")
    except OSError:
        pass


def windows_in_china() -> bool:
    """網頁還沒回報時區時：看 Windows 的時區是不是「中國標準時間」（台北、香港的是別的名稱）。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation") as k:
            return winreg.QueryValueEx(k, "TimeZoneKeyName")[0] == "China Standard Time"
    except (OSError, ImportError):
        return False


class WebMusic:
    """介面同 app/skills.py 的 Skill：name、title、description、triggers、guide、parameters、problem、
    check()、triggered()、run()、call()。publish(訊息) 把 music 訊息送給 JOBS 網頁。"""

    def __init__(self, publish, settings=None):
        meta, body = _frontmatter((SKILL_DIR / "SKILL.md").read_text("utf-8"))
        tool = json.loads((SKILL_DIR / "tool.json").read_text("utf-8"))
        self.name = meta.get("name") or "yt_music"
        self.title = meta.get("title") or "播放音樂／影片"
        self.description = meta.get("description", "")
        self.triggers = [t.strip().lower() for t in re.split(r"[,，、]", meta.get("triggers", "")) if t.strip()]
        self.guide = body.strip()
        self.parameters = tool["parameters"]
        self.problem = None
        self.publish, self.settings = publish, settings
        self.lock = threading.RLock()
        self.state = None            # None／"playing"／"paused"
        self.paused_by = None        # None／"wake"／"user"
        self.now = ""
        self.platform = ""
        self.query = ""
        self.order: list[str] = []   # 還沒試過的備用平台
        self.client: dict = {}       # 網頁回報的時區、語言

    def check(self):
        self.problem = None          # 搜尋是內建的（沒有 yt-dlp 也能搜 YouTube），不需要外部程式

    def triggered(self, text: str) -> bool:
        text = text.lower()
        return any(t in text for t in self.triggers)

    def _setting(self, key: str, choices, default: str = "auto") -> str:
        try:
            v = self.settings[key] if self.settings is not None else default
        except KeyError:
            v = default
        return v if v in choices else default

    def _china(self) -> bool:
        tz, lang = self.client.get("tz", ""), self.client.get("lang", "")
        return media.in_china(tz, lang) if (tz or lang) else windows_in_china()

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
        pref = self._setting("video_platform", ("auto",) + PLATFORMS)
        order = [p for p in media.platform_order(pref, self._china()) if p in PLATFORMS]
        notes, failed = [], 0
        for i, platform in enumerate(order):
            name = media.NAMES[platform]
            try:
                picks = candidates(media.search(platform, query, 10))
            except Exception as e:
                _log(f"{name} 搜尋「{query}」失敗：{type(e).__name__}: {e}")
                notes.append(f"{name} 搜尋失敗")
                failed += 1
                continue
            if not picks:
                notes.append(f"{name} 找不到")
                continue
            with self.lock:
                self.query, self.order = query, order[i + 1:]
            note = "，".join(notes)
            self._send_play(platform, picks, f"{note}，改用 {name}" if note else "")
            return (f"（{note}，改用 {name}）" if note else "") + f"正在用 {name} 播放：{picks[0]['title']}"
        if failed == len(order):
            return "搜尋影片失敗，可能是沒有網路或影音平台暫時連不上，請稍後再試。"
        return f"在 {'、'.join(media.NAMES[p] for p in order)} 都找不到「{query}」。"

    def _send_play(self, platform: str, picks: list[dict], note: str = ""):
        items = [{**{k: p.get(k) for k in ("id", "title", "duration", "thumb", "embed", "page")}, "audio": None}
                 for p in picks]
        with self.lock:
            self.state, self.paused_by, self.now, self.platform = "playing", None, picks[0]["title"], platform
        self.publish({"t": "music", "op": "play", "title": picks[0]["title"], "platform": platform,
                      "platform_name": media.NAMES[platform], "mode": "video", "note": note, "items": items,
                      "candidates": [p["id"] for p in picks]})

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

    # ── 固定說法（JobsWindow._send 先問這裡）────────────────────────────
    def quick(self, text: str) -> str | None:
        return quick_mode(text, self.paused_by is not None) if self.playing() else None

    # ── 選用函式（skills.each(...) 呼叫）───────────────────────────────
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
                self.publish({"t": "music", "op": "stop"})
            self.state, self.paused_by, self.order = None, None, []
            return was

    def pause(self, reason: str = "user") -> bool:
        with self.lock:
            if not self.playing():
                return False
            if self.paused_by is None:
                self.publish({"t": "music", "op": "pause"})
            if self.paused_by is None or reason == "user":
                self.paused_by = reason
            self.state = "paused"
            return True

    def resume(self, reason: str = "user") -> bool:
        with self.lock:
            if not self.playing() or self.paused_by is None or (reason == "wake" and self.paused_by != "wake"):
                return False
            self.publish({"t": "music", "op": "resume"})
            self.state, self.paused_by = "playing", None
            return True

    # ── 網頁回報（JobsWindow._on_web_action）────────────────────────────
    def hello(self, msg: dict):
        self.client = {"tz": str(msg.get("tz") or "")[:64], "lang": str(msg.get("lang") or "")[:32]}

    def on_client(self, state: str, msg: dict | None = None) -> str | None:
        """網頁回報播放器狀態；要提示使用者時回傳那句話。"""
        msg = msg or {}
        with self.lock:
            if state == "playing":
                if self.paused_by == "wake":
                    return None                         # 晚到的回報（已經因為喚醒而暫停）
                title = str(msg.get("title") or "").strip()[:200]
                if title:
                    self.now = title
                if msg.get("platform") in media.PLATFORMS:
                    self.platform = msg["platform"]
                self.state, self.paused_by = "playing", None
            elif state == "paused":
                if self.state is not None and self.paused_by is None:
                    self.state, self.paused_by = "paused", "user"     # 使用者在播放卡片上按了暫停
            elif state in ("ended", "closed"):
                self.state, self.paused_by, self.order = None, None, []
            elif state == "error":
                order, query, failed = self.order, self.query, self.platform
                self.state, self.paused_by, self.order = None, None, []
                if order and query:
                    threading.Thread(target=self._fallback, args=(order, query, failed), name="music-fallback",
                                     daemon=True).start()
                    return f"{media.NAMES.get(failed, '這個平台')} 的影片不能在這裡播放，改用 {media.NAMES[order[0]]} 試試看。"
                return f"「{self.now}」無法播放，換一首試試看。"
        return None
