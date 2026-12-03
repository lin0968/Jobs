"""腳本意圖：常見的固定說法直接用規則解析，不經模型（4B 解析時間、數字、設備容易出錯，而且慢）。

match(text, ctx) 回傳 Intent 或 None；None 代表交給模型（工具路由或一般聊天）。
順序：畫面情境（確認中、失敗中、響鈴中）→ 介面操作 → 家電 → 鬧鐘提醒 → 附近美食 → 天氣 → 報告／會議紀錄 → 換頁。
"""
import re
from dataclasses import dataclass, field

from . import timeparse
from .weather import DAYS, find_city

PAGES = {
    "monitor": ["雲監視器", "監視器", "監控畫面", "監控", "攝影機", "鏡頭", "監視畫面"],
    "drive": ["雲端硬碟", "雲端", "硬碟", "相簿", "照片", "相片"],
    "docs": ["文書處理", "文書", "文件"],
    "butler": ["智慧管家", "管家", "智慧家庭", "家電控制", "控制家電", "家電頁"],
    "home": ["主畫面", "首頁", "主選單", "主頁", "主頁面"],
    "standby": ["待機畫面", "待機", "休眠"],
}
PAGE_NAMES = {"monitor": "雲監視器", "drive": "雲端硬碟", "docs": "文書處理", "butler": "智慧管家",
              "home": "主畫面", "standby": "待機畫面"}
DEVICES = {"冷氣機": "ac", "冷氣": "ac", "空調": "ac", "電燈": "light", "燈光": "light", "燈": "light", "電視": "tv",
           "電風扇": "fan", "風扇": "fan", "除濕機": "dehumidifier", "空氣清淨機": "purifier", "清淨機": "purifier"}
ROOMS = {"客廳": "客廳", "臥室": "臥室", "主臥": "臥室", "房間": "臥室", "睡房": "臥室", "書房": "書房", "廚房": "廚房"}
MODES = {"冷房": "cool", "冷氣模式": "cool", "除濕": "dry", "送風": "fan", "暖氣": "heat", "暖房": "heat", "自動模式": "auto"}
N = timeparse.NUM

WAKE = re.compile(r"^(?:嘿|黑|哈囉|嗨|喂)?[，,\s]*(?:小賈維斯|賈維斯|jarvis|jobs)[，,。！!\s]*", re.I)
CALL = re.compile(r"^(?:嘿|黑|哈囉|嗨|喂)[，,。！!\s]*")
PUNCT = re.compile(r"[，,。．.！!？?、～~…\s「」『』\"']+")
POLITE_HEAD = re.compile(r"^(?:請你|請|麻煩你|麻煩|可以幫我|能不能幫我|可不可以幫我|你可以幫我|幫我|替我|給我|那就|那|好(?=..)|嗯(?=..))+")
POLITE_TAIL = re.compile(r"(?:好嗎|好不好|可以嗎|行嗎|吧|喔|哦|啦|呢|唷|謝謝|謝啦)+$")


@dataclass
class Intent:
    kind: str
    args: dict = field(default_factory=dict)


@dataclass
class Context:
    awaiting: str | None = None         # "confirm"／"error"／"ring"：畫面正在等使用者回答
    task_running: bool = False          # 研究報告等長時間工作進行中
    last_device: tuple | None = None    # (種類, 房間)，給「再降低兩度」這種沒說設備的句子用
    default_city: str = "高雄"
    now: object = None                  # 測試用：固定「現在」的時間


def clean(text: str) -> str:
    """去掉喚醒詞、標點與客套話，留下核心指令。"""
    text = WAKE.sub("", text.strip())
    text = PUNCT.sub("", text)
    for _ in range(2):
        text = POLITE_HEAD.sub("", text)
        text = POLITE_TAIL.sub("", text)
    return text


def _has(text: str, words) -> bool:
    return any(w in text for w in words)


# ── 畫面情境 ────────────────────────────────────────────────────
YES = re.compile(r"^(確認|確定|好的?|好啊|對|是的?|沒錯|可以|執行|沒問題|ok|嗯|要)", re.I)
NO = re.compile(r"^(取消|不要|不用|算了|不|否|先不要|等一下|別)")
RETRY = re.compile(r"(再試|重試|重新嘗試|重新試|再一次|再來一次|好的?$|好啊|要)")
STOP_RING = re.compile(r"(關掉|關閉|停止|停|知道了|起來了|起床了|好了|好的?$|閉嘴|別響)")
SNOOZE = re.compile(r"(貪睡|再睡|晚點再叫|等一下再叫|五分鐘後再叫|再五分鐘)")


def _context(core: str, ctx: Context) -> Intent | None:
    if ctx.awaiting == "ring":
        if SNOOZE.search(core):
            return Intent("snooze")
        if STOP_RING.search(core):
            return Intent("stop_ring")
    short = len(core) <= 6                  # 確認／取消只接受簡短回答，長句當成新指令
    if ctx.awaiting == "confirm" and short:
        if NO.match(core):
            return Intent("cancel")
        if YES.match(core):
            return Intent("confirm")
    if ctx.awaiting == "error" and short:
        if NO.match(core):
            return Intent("cancel")
        if RETRY.search(core):
            return Intent("retry")
    return None


# ── 音量：up／down（約 10%）、mute／unmute、set（level 0～100，「調到最大」＝100、「最小」＝10）──
_VOL = r"(?:音量|聲音|声音)"
_MORE = r"(?:一?點|一?点|一些|些|點兒|点儿)"
VOL_UNMUTE = re.compile(r"(取消靜音|取消静音|解除靜音|解除静音|恢復聲音|恢复声音|打開聲音|打开声音|開啟聲音|开启声音)")
VOL_MUTE = re.compile(r"(靜音|静音|(?:關掉|关掉|關閉|关闭)(?:聲音|声音))")
VOL_MAX = re.compile(rf"{_VOL}(?:調|调|開|开|設|设|放|加)?(?:到|成)?最大|最大聲|最大声")
VOL_MIN = re.compile(rf"{_VOL}(?:調|调|開|开|設|设|關|关|放|降)?(?:到|成)?最小|最小聲|最小声")
VOL_SET = re.compile(rf"{_VOL}(?:要|再)?(?:調到|调到|調成|调成|調為|设为|設成|设成|設為|設定為|設定成|設定到|设置为|设置成|設置為|"
                     rf"開到|开到|調|调|設|设|開|开|到|在)?(?P<pct>百分之)?(?P<n>百|一百|{N})(?P<sign>%|％|趴)?(?:左右)?(?:就好|就行|就可以)?$")
VOL_DOWN_FIRST = re.compile(r"(太大聲|太大声|聲音太大|声音太大|音量太大|太吵|好吵|很吵|有點吵|有点吵)")
VOL_UP_FIRST = re.compile(r"(太小聲|太小声|聲音太小|声音太小|音量太小|聽不(太)?清楚|听不(太)?清楚|聽不到|听不到)")
VOL_UP = re.compile(rf"{_VOL}再?(?:調|调|開|开|加|放|拉|提|弄)?得?(?:大|高)|(?:調大|调大|調高|调高|提高|加大|增加|放大|開大|开大|拉高|升高|提升){_VOL}|"
                    rf"(?:大聲|大声){_MORE}|(?:調|调|再|說|说|講|讲|開|开)?(?:大聲|大声)$")
VOL_DOWN = re.compile(rf"{_VOL}再?(?:調|调|關|关|降|減|减|放|拉|弄)?得?(?:小|低)|(?:調小|调小|調低|调低|降低|減少|减少|減小|减小|關小|关小|拉低|放小|降){_VOL}|"
                      rf"(?:小聲|小声){_MORE}|(?:調|调|再|說|说|講|讲|關|关)?(?:小聲|小声)$")


def _volume(core: str) -> Intent | None:
    if VOL_UNMUTE.search(core):
        return Intent("volume", {"dir": "unmute"})
    if VOL_MUTE.search(core):
        return Intent("volume", {"dir": "mute"})
    if VOL_MAX.search(core):
        return Intent("volume", {"dir": "set", "level": 100})
    if VOL_MIN.search(core):
        return Intent("volume", {"dir": "set", "level": 10})
    m = VOL_SET.search(core)
    if m:
        raw = m.group("n")
        n = 100 if raw in ("百", "一百") else timeparse.number(raw)
        if n is not None:
            if not (m.group("pct") or m.group("sign")) and n <= 10:
                n *= 10                     # 「音量調到 5」當成 10 段的第 5 段
            return Intent("volume", {"dir": "set", "level": max(0, min(100, n))})
    if VOL_DOWN_FIRST.search(core):
        return Intent("volume", {"dir": "down"})
    if VOL_UP_FIRST.search(core) or VOL_UP.search(core):
        return Intent("volume", {"dir": "up"})
    if VOL_DOWN.search(core):
        return Intent("volume", {"dir": "down"})
    return None


# ── 介面操作 ────────────────────────────────────────────────────
def _interface(core: str, ctx: Context) -> Intent | None:
    if re.fullmatch(r"(沒事了?|沒有了|不用了|結束(對話)?|好了|謝謝你?|掰掰|再見|拜拜|就這樣)", core):
        return Intent("end")
    if re.fullmatch(r"(安靜|安靜一點|停止說話|停一下|別說了|不要說了|閉嘴|先停|停)", core):
        return Intent("stop_speaking")
    if re.search(r"(打開|開啟|進入|開)設定", core):
        return Intent("settings", {"open": True})
    if re.search(r"(關閉|關掉|離開)設定", core):
        return Intent("settings", {"open": False})
    volume = _volume(core)
    if volume:
        return volume
    if re.fullmatch(r"(返回|上一頁|回上一頁|退出|離開|回去|上一層)", core):
        return Intent("back")
    if ctx.task_running and re.search(r"(做到哪|進度|還要多久|完成了沒|好了沒|做好了沒|多久會好|好了嗎|完成了嗎|寫好了嗎)", core):
        return Intent("progress")
    if ctx.task_running and re.fullmatch(r"(取消|停止|中止)(報告|研究報告|工作|任務)?(製作)?", core):
        return Intent("cancel_task")
    return None


# ── 家電 ────────────────────────────────────────────────────────
SET_TEMP = re.compile(rf"(?:調到|調成|調為|設定成|設定為|設定到|設成|設為|設定|開到|調|設|開)\s*(?P<n>{N})\s*度")
TEMP_ONLY = re.compile(rf"^(?P<n>{N})\s*度$")
UP = re.compile(rf"(?:調高|升高|提高|增加|加|升|往上調|再高)\s*(?P<n>{N})?\s*度?")
DOWN = re.compile(rf"(?:調低|降低|降|減|減少|往下調|再低)\s*(?P<n>{N})?\s*度?")
ALL_OFF = re.compile(r"(關閉|關掉|關上|關)(家裡)?(所有|全部)的?(家電|電器|設備|電源)|(所有|全部)(的)?(家電|電器|設備)(都)?(關閉|關掉|關)|全部關掉")
ON = re.compile(r"(打開|開啟|啟動|開一下|開)")
OFF = re.compile(r"(關掉|關閉|關上|關一下|熄掉|熄了|熄滅|熄|關)")
# 沒說設備、但明確要把某個地方弄涼／弄暖：「幫我把客廳弄涼一點」→ 冷氣。「把湯弄涼一點」不算（沒有房間）
COOL_REQ = re.compile(r"(弄|變|調|吹)得?(涼|冷)快?(一點|一些|些)|涼快一點")
WARM_REQ = re.compile(r"(弄|變|調)得?(暖|熱)和?(一點|一些|些)")


def _device(core: str, ctx: Context) -> Intent | None:
    if ALL_OFF.search(core):
        return Intent("all_off")
    kind = next((k for w, k in DEVICES.items() if w in core), None)
    room = next((r for w, r in ROOMS.items() if w in core), None)
    temp_words = ("度" in core) or bool(re.search(r"(冷一點|涼一點|熱一點|暖一點|太冷|太熱)", core))
    if kind is None:
        want = "down" if COOL_REQ.search(core) else "up" if WARM_REQ.search(core) else None
        if want and (room or re.search(r"(家裡|屋裡|屋內|室內|房子)", core)
                     or re.match(r"(幫我|請|麻煩)?(把)?(這裡|這邊)?(弄|變|調|吹)", core)):
            last = ctx.last_device[1] if ctx.last_device and ctx.last_device[0] == "ac" else None
            return Intent("device", {"kind": "ac", "room": room or last, "action": want, "value": 1})
        # 「再降低兩度」「二十六度」這種沒說設備的：接著上一次操作的冷氣
        if not temp_words or not ctx.last_device or ctx.last_device[0] != "ac":
            return None
        kind, room = "ac", room or ctx.last_device[1]
    args = {"kind": kind, "room": room}
    m = SET_TEMP.search(core) or TEMP_ONLY.search(core)
    if m and kind == "ac":
        value = timeparse.number(m.group("n"))
        return Intent("device", {**args, "action": "set", "value": value}) if value is not None else None
    if kind == "ac" and re.search(r"(冷一點|涼一點|太熱)", core):
        return Intent("device", {**args, "action": "down", "value": 1})
    if kind == "ac" and re.search(r"(熱一點|暖一點|太冷)", core):
        return Intent("device", {**args, "action": "up", "value": 1})
    for pattern, action in ((UP, "up"), (DOWN, "down")):
        m = pattern.search(core)
        if m and kind == "ac" and ("度" in core or "溫度" in core or m.group("n")):
            value = timeparse.number(m.group("n")) if m.group("n") else 1
            return Intent("device", {**args, "action": action, "value": value or 1})
    if kind == "ac":
        mode = next((v for w, v in MODES.items() if w in core), None)
        if mode:
            return Intent("device", {**args, "action": "mode", "value": mode})
        fan = ("high" if re.search(r"(強風|風量(調)?(大|強))", core) else "low" if re.search(r"(弱風|風量(調)?(小|弱))", core)
               else "auto" if re.search(r"(自動風|風量自動)", core) else None)
        if fan:
            return Intent("device", {**args, "action": "fan", "value": fan})
    if re.search(r"(狀態|幾度|開著嗎|關了嗎|有沒有開|有沒有關|開了沒|關了沒|是開|是關)", core):
        return Intent("device_status", args)
    off = OFF.search(core)
    on = ON.search(core)
    if off and (not on or off.start() <= on.start()):
        return Intent("device", {**args, "action": "off"})
    if on:
        return Intent("device", {**args, "action": "on"})
    return None


# ── 鬧鐘、提醒 ──────────────────────────────────────────────────
ALARM_WORDS = ("鬧鐘", "叫我", "叫醒", "叫起來", "鬧鈴", "提醒", "跟我說一聲", "到時候跟我說", "到時候告訴我", "通知我")
TELL_ME = re.compile(r"(到時候)?(跟我說一聲|跟我說|告訴我一聲|告訴我|通知我)")
TIME_BITS = re.compile(rf"(大後天|後天|明天|明日|明早|明晚|今天|今晚|今早|下個?(?:星期|禮拜|週|周)[一二三四五六日天]|"
                       rf"(?:星期|禮拜|週|周)[一二三四五六日天]|凌晨|清晨|早上|上午|中午|下午|傍晚|晚上|半夜|夜裡|"
                       rf"\d{{1,2}}[:：]\d{{2}}|{N}\s*(?:點鐘|點|時)(?:半|一刻|三刻|{N}分?)?|"
                       rf"(?:{N}|半)\s*個?\s*半?\s*(?:小時|鐘頭|分鐘|分)\s*(?:之後|以後|後)?)")


def _alarm(core: str, ctx: Context) -> Intent | None:
    if re.search(r"(取消|刪除|刪掉|關掉|清除)(所有|全部)?的?(鬧鐘|提醒)", core):
        return Intent("alarm_cancel")
    if re.search(r"(有哪些|有什麼|有幾個|查看|看一下|列出)(鬧鐘|提醒)|(鬧鐘|提醒)(有哪些|設了什麼|是幾點)", core):
        return Intent("alarm_list")
    if not _has(core, ALARM_WORDS):
        return None
    when = timeparse.parse(core, ctx.now, morning=bool(re.search(r"(起床|叫起來|叫醒)", core)))
    if when is None:
        # 「幫我設鬧鐘」才問幾點；「鬧鐘是誰發明的」這種問題交給模型
        return Intent("alarm_need_time") if re.search(r"(設定?|定個?|叫我|叫醒|叫起來|提醒我|幫我|響)", core) else None
    kind = "reminder" if ("提醒" in core or TELL_ME.search(core)) else "alarm"
    label = ""
    m = re.search(r"提醒(?:我|一下)?(.*)", core)
    if m:
        label = TIME_BITS.sub("", m.group(1))
        label = re.sub(r"^(要|去|該|記得)", "", label).strip()
    elif TELL_ME.search(core):              # 「等等三點要開會，到時候跟我說一聲」→ 提醒「開會」
        label = TIME_BITS.sub("", TELL_ME.sub("", core))
        label = re.sub(r"(等等|等一下|待會|等會兒?|晚點)", "", label)
        label = re.sub(r"^(我)?(要|得|該|會)", "", label).strip()
    elif "起床" in core or "叫起來" in core:
        label = "起床"
    if kind == "reminder" and not label:
        label = "提醒"
    return Intent("alarm", {"at": when.at, "label": label, "kind": kind, "relative": when.relative})


# ── 天氣 ────────────────────────────────────────────────────────
WEATHER = re.compile(r"(天氣|氣溫|會不會(很|太)?(下雨|熱|冷)|會下雨嗎|下不下雨|在下雨|降雨|要不要帶(傘|外套)|帶傘|冷不冷|熱不熱|"
                     r"幾度(?!.*冷氣))")
# 問天氣「知識」而不是問某地的天氣：交給模型回答
WEATHER_TALK = re.compile(r"(準不準|為什麼|為何|是什麼|怎麼看|怎麼預測|原理|預報員|形成)")
NOT_PLACE = ("今天", "明天", "後天", "大後天", "現在", "外面", "外頭", "這裡", "我們這", "這邊", "那邊", "的", "會", "看", "查",
             "我想知道", "想知道", "請問", "去", "在", "要不要帶", "帶")


def _weather(core: str, ctx: Context) -> Intent | None:
    if not WEATHER.search(core) or _has(core, DEVICES) or WEATHER_TALK.search(core):
        return None
    day = 0
    for word, d in sorted(DAYS.items(), key=lambda kv: -len(kv[0])):
        if word in core:
            day = d
            break
    if "明早" in core or "明晚" in core:
        day = 1
    place = find_city(core)
    if not place:
        m = re.match(r"^(?:查一?下|查查|看一?下|告訴我|說一下)?(?P<p>.+?)(?:今天|明天|後天|大後天)?的?"
                     r"(?:天氣|氣溫|會不會|下不下|在下雨|降雨|冷不冷|熱不熱|幾度|要不要帶)", core)
        cand = m.group("p") if m else ""
        for w in NOT_PLACE:
            cand = cand.replace(w, "")
        place = cand if 2 <= len(cand) <= 8 else None
    return Intent("weather", {"place": place or ctx.default_city, "day": day})


# ── 研究報告、會議紀錄 ──────────────────────────────────────────
def _documents(core: str) -> Intent | None:
    if re.search(r"(打開|開啟|看一下|看看|給我看)(剛剛|剛才|那份|上一份)?的?(研究)?報告", core):
        return Intent("report_open")
    if re.search(r"(整理|做|寫|彙整|摘要|產生)(一下)?(一份)?的?(會議紀錄|會議記錄|會議重點|會議摘要)", core):
        return Intent("minutes")
    # 研究報告：只處理主題很明確的說法（「關於 X 的報告」「做一份 X 的報告」），其他說法交給模型抓主題
    if re.search(r"(做|寫|製作|撰寫|產生|準備|整理).*報告", core) and not re.search(r"(嗎|呢|沒|了沒|技巧|方法|怎麼|如何)", core):
        if re.fullmatch(r"(做|寫|製作|撰寫|產生|準備)(一下)?(一|兩)?(份|篇|個)?(研究|分析)?報告(給我)?", core):
            return Intent("report_need_topic")
        m = (re.search(r"(?:關於|有關)(?P<t>[^，,。的]{2,20})的?(?:研究|分析)?報告", core)
             or re.search(r"^(?:做|寫|製作|撰寫|準備)(?:一|兩)?(?:份|篇|個)(?P<t>[^，,。]{2,20}?)的(?:研究|分析)?報告(?:給我)?$", core))
        if m:
            return Intent("report", {"topic": m.group("t").strip()})
    return None


# ── 附近美食 ────────────────────────────────────────────────────
FOOD = re.compile(r"(美食|餐廳|餐館|飯館|食堂|小吃|好吃|吃的|吃什麼|吃飯|吃東西|可以吃|早午餐|早餐|午餐|午飯|晚餐|晚飯|宵夜|消夜|"
                  r"咖啡|拉麵|牛肉麵|火鍋|麻辣鍋|涮涮鍋|壽司|燒肉|燒烤|牛排|披薩|漢堡|炸雞|素食|蔬食|甜點|甜品|麵包店|飲料店|手搖|"
                  r"便當|水餃|鍋貼|滷肉飯|魯肉飯|速食|料理|麵店|海鮮)")
FOOD_KIND = re.compile(r"(早午餐|早餐|宵夜|消夜|咖啡|牛肉麵|拉麵|火鍋|麻辣鍋|涮涮鍋|壽司|燒肉|燒烤|牛排|披薩|漢堡|炸雞|素食|蔬食|"
                       r"甜點|甜品|麵包|飲料|手搖|便當|水餃|鍋貼|餃子|滷肉飯|魯肉飯|速食|日本料理|日式|韓國料理|韓式|泰式|"
                       r"泰國菜|義大利麵|義式|海鮮)")
NEAR = re.compile(r"(附近|周邊|週邊|周圍|週圍|周遭|一帶|鄰近|旁邊)")
# 問吃的「知識」或作品，不是要找店：交給模型
FOOD_TALK = re.compile(r"(怎麼做|做法|作法|食譜|怎麼煮|怎麼弄|熱量|卡路里|營養|為什麼|是什麼|什麼意思|好吃嗎|好不好吃|歷史|由來|"
                       r"起源|英文|怎麼說|發明|方法|健康嗎|會胖|減肥|電影|影片|節目|漫畫|動畫|歌|頻道)")
FIND_SHOP = re.compile(r"(哪裡|哪邊|哪家|哪間)(有|可以|的)?.{0,8}?" + FOOD.pattern
                       + r"|(推薦|介紹|找|搜尋|查|列出)(一下|一些|幾家|幾間|一家|一間|個)?.{0,8}?(餐廳|餐館|美食|小吃|吃的|店|館|廳|"
                       + FOOD_KIND.pattern + ")")
PLACE_HEAD = re.compile(r"^(?:我想|我要|想要|想|要|推薦一下|推薦|介紹|找一下|找找|找|搜尋|查一下|查詢|查|看看|看一下|告訴我|"
                        r"列出|有沒有|哪裡有|現在|我人在|人在|我在|在|去)+")
HERE_WORDS = {"這", "這裡", "這邊", "我", "我家", "我們家", "我們", "家", "家裡", "我這", "我這邊", "我這裡", "我們這", "我們這邊",
             "你", "目前位置", "現在位置", "我的位置", "目前的位置", "現在的位置", "公司", "我公司", "學校"}


def _places(core: str) -> Intent | None:
    if not FOOD.search(core) or FOOD_TALK.search(core):
        return None
    near = NEAR.search(core)
    if not near and not FIND_SHOP.search(core):
        return None
    kind = FOOD_KIND.search(core)
    place = None
    if near:
        cand = PLACE_HEAD.sub("", core[:near.start()]).rstrip("的")
        place = cand if cand and cand not in HERE_WORDS and len(cand) <= 12 else None      # 「我家附近」＝使用者的位置
    return Intent("places", {"keyword": kind.group(1) if kind else "", "place": place or find_city(core)})


# ── 換頁 ────────────────────────────────────────────────────────
NAV_VERB =r"(?:打開|開啟|進入|切到|切換到|切換|去|到|回到|回|顯示|看看|看一下|看|開|找)"


def _navigate(core: str) -> Intent | None:
    if re.search(r"看(看|一下)?(客廳|家裡|門口|臥室|房間|廚房|寶寶|小孩|狗|貓|監視)", core):
        return Intent("nav", {"page": "monitor"})
    if re.search(r"(找|搜尋|看)(一下)?(照片|相片|相簿)", core):
        return Intent("nav", {"page": "drive"})
    if re.search(r"(寫|打)(一份)?(文件|信)|打字", core) and "報告" not in core:
        return Intent("nav", {"page": "docs"})
    for page, words in PAGES.items():
        for w in words:
            if core == w or re.fullmatch(rf"{NAV_VERB}{w}(?:畫面|頁面|頁|功能)?", core) \
                    or re.fullmatch(rf"{w}(?:畫面|頁面|頁)", core):
                return Intent("nav", {"page": page})
    return None


def match(text: str, ctx: Context | None = None) -> Intent | None:
    ctx = ctx or Context()
    core = clean(text)
    light = PUNCT.sub("", WAKE.sub("", text.strip()))      # 確認／取消只去掉喚醒詞與標點（「好的」不能被當成客套話刪掉）
    if not core and not light:
        return None
    for step in (lambda: _context(light, ctx), lambda: _interface(core, ctx), lambda: _device(core, ctx),
                 lambda: _alarm(core, ctx), lambda: _places(core), lambda: _weather(core, ctx), lambda: _documents(core),
                 lambda: _navigate(core)):
        intent = step()
        if intent:
            return intent
    return None
