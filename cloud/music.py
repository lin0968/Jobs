"""播放 YouTube 音樂（雲端版）：伺服器用 yt-dlp 搜尋，使用者的瀏覽器用 YouTube 內嵌播放器播放。

說明、觸發詞、參數沿用桌面版技能 skills/yt_music（SKILL.md、tool.json），模型判斷方式完全相同；
不從伺服器下載音訊，因為機房 IP 下載 YouTube 常被擋，而且聲音本來就要在使用者那邊出來。
暫停的規則與桌面版相同：喚醒時自動暫停（"wake"），說完自動接著播；使用者自己說暫停（"user"）就不會自動接著播。
"""
import json
import threading

from app.paths import ROOT
from app.skills import _frontmatter

SKILL_DIR = ROOT / "skills" / "yt_music"
MAX_SONG_SECONDS = 12 * 60
CANDIDATES = 5


def search(query: str, count: int = 10) -> list[dict]:
    from yt_dlp import YoutubeDL
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{count}:{query}", download=False)
    return [{"id": e["id"], "title": e.get("title") or "", "duration": e.get("duration")}
            for e in info.get("entries") or [] if e and e.get("id")]


def candidates(results: list[dict]) -> list[dict]:
    """像單曲的（有長度、30 秒～12 分鐘）排前面；某些影片不允許嵌入，所以多給幾個備用。"""
    songs = [r for r in results if r["duration"] and 30 <= r["duration"] <= MAX_SONG_SECONDS]
    others = [r for r in results if r not in songs]
    return (songs + others)[:CANDIDATES]


class CloudMusic:
    """介面同 app/skills.py 的 Skill：name、title、description、triggers、guide、parameters、problem、
    check()、triggered()、run()、call()。每個 Session 一份（播放狀態是每個人自己的）。"""

    def __init__(self, channel):
        meta, body = _frontmatter((SKILL_DIR / "SKILL.md").read_text("utf-8"))
        tool = json.loads((SKILL_DIR / "tool.json").read_text("utf-8"))
        self.name = meta.get("name") or "yt_music"
        self.title = meta.get("title") or "播放 YouTube 音樂"
        self.description = meta.get("description", "")
        self.triggers = [t.strip().lower() for t in meta.get("triggers", "").replace("，", ",").replace("、", ",").split(",")
                         if t.strip()]
        self.guide = body.strip()
        self.parameters = tool["parameters"]
        self.problem = None
        self.channel = channel
        self.lock = threading.RLock()
        self.state = None            # None／"playing"／"paused"（瀏覽器回報）
        self.paused_by = None        # None／"wake"／"user"
        self.now = ""

    def check(self):
        try:
            import yt_dlp  # noqa: F401
            self.problem = None
        except ImportError:
            self.problem = "伺服器沒有安裝 yt-dlp"

    def triggered(self, text: str) -> bool:
        text = text.lower()
        return any(t in text for t in self.triggers)

    # ── 模型判斷要用這個工具時（ChatWorker 的背景執行緒）─────────────────
    def run(self, arguments: dict):
        mode = str(arguments.get("mode") or "").strip()
        query = str(arguments.get("query") or "").strip()
        if mode == "stop":
            return "已停止播放音樂。" if self.stop() else "目前沒有在播放音樂。"
        if mode == "pause":
            return "音樂已暫停，說「繼續播放」可以接著聽。" if self.pause("user") else "目前沒有在播放音樂。"
        if mode == "resume":
            return "已繼續播放音樂。" if self.resume("user") else "目前沒有暫停中的音樂。"
        if mode not in ("song", "artist") or not query:
            return "沒有說要播放哪首歌或哪位歌手。"
        try:
            picks = candidates(search(query, 10))
        except Exception as e:
            return f"搜尋 YouTube 失敗（{str(e)[:60]}），可能是伺服器的網路被 YouTube 限制。"
        if not picks:
            return f"在 YouTube 找不到「{query}」。"
        with self.lock:
            self.state, self.paused_by, self.now = "playing", None, picks[0]["title"]
        self.channel.send_json({"t": "music", "op": "play", "title": picks[0]["title"],
                                "candidates": [p["id"] for p in picks]}, to="owner")
        return "正在播放：" + picks[0]["title"]

    # ── 選用函式（Session 用 skills.each(...) 呼叫）──────────────────────
    def call(self, hook: str, *args):
        fn = {"stop": self.stop, "pause": self.pause, "resume": self.resume,
              "playing": self.playing, "speech_hint": self.speech_hint}.get(hook)
        return fn(*args) if fn else None

    def playing(self) -> bool:
        return self.state is not None

    def speech_hint(self) -> str:
        return "停止播放、暫停一下、繼續播放" if self.playing() else ""

    def stop(self) -> bool:
        with self.lock:
            was = self.playing()
            if was:
                self.channel.send_json({"t": "music", "op": "stop"}, to="owner")
            self.state, self.paused_by = None, None
            return was

    def pause(self, reason: str = "user") -> bool:
        with self.lock:
            if not self.playing():
                return False
            if self.paused_by is None:
                self.channel.send_json({"t": "music", "op": "pause"}, to="owner")
            if self.paused_by is None or reason == "user":
                self.paused_by = reason
            self.state = "paused"
            return True

    def resume(self, reason: str = "user") -> bool:
        with self.lock:
            if not self.playing() or self.paused_by is None or (reason == "wake" and self.paused_by != "wake"):
                return False
            self.channel.send_json({"t": "music", "op": "resume"}, to="owner")
            self.state, self.paused_by = "playing", None
            return True

    def on_client(self, state: str) -> str | None:
        """瀏覽器回報播放器狀態；播不了時回傳要提示使用者的話。"""
        with self.lock:
            if state in ("ended", "error"):
                self.state, self.paused_by = None, None
                return f"「{self.now}」無法在網頁播放，換一首試試看。" if state == "error" else None
            if state == "playing" and self.paused_by is None:
                self.state = "playing"
        return None
