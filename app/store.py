"""設定與記憶：存成 data/ 下的 JSON 檔。"""
import json
import re
import time

import config
from .paths import DATA


def _load(path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _save(path, value):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


class Settings:
    DEFAULTS = {
        "system_prompt": config.DEFAULT_SYSTEM_PROMPT.format(name=config.APP_NAME),
        "speak": True,          # 朗讀回覆
        "speed": 1.0,           # 朗讀語速
        "camera": "", "microphone": "", "speaker": "",   # 上次選的裝置名稱
        "wake": False,                      # 喚醒詞（開啟後麥克風會持續聆聽，只在本機處理）
        "wake_sensitivity": 4,              # 1～5，越高越容易喚醒
        "voice_threshold": 0.5,             # 聲紋相似度門檻
        # 每位使用者的喚醒詞與聲紋存在 data/profiles.json（見 profiles.py）
        # 模型來源（API 金鑰另外加密存在 data/secrets.json，見 secret.py）
        "llm_source": "local",              # "local"：本機 llama.cpp；"openai"：OpenAI 相容 API；"claude"：Claude API
        "local_model": config.MODEL,        # 本機模型：config.MODELS 的鍵
        "backend": config.BACKEND,          # "auto"：有顯示卡就用；"cpu"：只用 CPU
        "openai_base": config.OPENAI_BASE,
        "openai_model": "",
        "claude_model": config.CLAUDE_MODEL,
        "claude_effort": "low",             # 思考程度：low 最快（語音對話用），medium、high 較仔細但較慢
        "ui": "jobs",                       # "jobs"：Ssun JOBS 網頁介面；"classic"：原本的對話視窗
        "city": "高雄",                     # 天氣預設城市
        "fullscreen": False,                # JOBS 介面全螢幕（kiosk）
        "standby_after": 60,                # 主畫面閒置幾秒進入待機
        "conversation_seconds": 60,         # 喚醒後免喚醒時間：叫醒或回答完後幾秒內不用喚醒詞也能接著說（10～300）
        "sim_offline": False,               # 模擬家電離線（展示失敗畫面）
        # 雲端版的影音（cloud/music.py）：優先的影音平台 auto／youtube／bilibili／youku（auto：中國大陸用優酷，其他用 YouTube）
        "video_platform": "auto",
        "play_mode": "auto",                # auto（手機、平板只放聲音，電腦看影片）／video／audio
    }

    def __init__(self, folder=None):
        self.path = (folder or DATA) / "settings.json"      # 雲端版：每個帳號自己的資料夾
        self.values = {**self.DEFAULTS, **_load(self.path, {})}
        # 舊版的「回答完後幾秒內可以接著說」（3～30 秒，預設 8）：改成 conversation_seconds（預設 60），舊值不沿用
        self.values.pop("followup_seconds", None)

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        if self.values.get(key) != value:
            self.values[key] = value
            # 只存和預設不同的項目，之後程式的預設值更新時才會跟著生效
            _save(self.path, {k: v for k, v in self.values.items() if v != self.DEFAULTS.get(k)})


_REMEMBER = re.compile(r"^\s*(?:請|麻煩|幫我)?\s*(?:記住|記得|記下|記一下)[，,：:\s]*(.+)$", re.S)


class Memory:
    def __init__(self, folder=None):
        self.path = (folder or DATA) / "memory.json"
        self.items: list[dict] = _load(self.path, [])

    def add(self, text: str):
        text = text.strip()
        if text and all(m["text"] != text for m in self.items):
            self.items.append({"text": text, "time": time.strftime("%Y-%m-%d %H:%M")})
            _save(self.path, self.items)

    def remove(self, index: int):
        if 0 <= index < len(self.items):
            del self.items[index]
            _save(self.path, self.items)

    def capture(self, message: str, who: str = "") -> bool:
        """使用者說「記住……」時把內容存起來。有存就回 True。
        who：知道是誰說的（用喚醒詞觸發）就記成「小明：我住台中」，多人共用時才不會搞混「我」是誰。"""
        m = _REMEMBER.match(message)
        if not m:
            return False
        text = m.group(1).rstrip("。.！! ")
        self.add(f"{who}：{text}" if who else text)
        return True

    def prompt(self) -> str:
        if not self.items:
            return ""
        return "\n\n以下是使用者要你記住的事：\n" + "\n".join(f"- {m['text']}" for m in self.items)
