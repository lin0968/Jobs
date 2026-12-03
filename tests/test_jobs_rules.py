"""Ssun JOBS 腳本層測試：時間解析、意圖、家電模擬、鬧鐘。不需要模型、不連網。

執行：.venv\\Scripts\\python.exe tests\\test_jobs_rules.py
"""
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.jobs import intents, places, timeparse  # noqa: E402
from app.jobs.alarms import Alarms  # noqa: E402
from app.jobs.home import DeviceError, Home  # noqa: E402
from app.jobs.weather import describe_code, find_city, normalize  # noqa: E402

NOW = datetime(2026, 11, 26, 20, 30)          # 星期四晚上
failures = []


def check(name, got, want):
    if got != want:
        failures.append(f"{name}: got {got!r}, want {want!r}")


def at(day, hour, minute=0):
    return (NOW.replace(hour=0, minute=0) + timedelta(days=day, hours=hour, minutes=minute))


# ── 時間 ──
TIMES = {
    "明天早上七點叫我起床": at(1, 7),
    "明早七點半": at(1, 7, 30),
    "明天七點": at(1, 7),
    "明天三點開會": at(1, 15),
    "明天下午三點十五分": at(1, 15, 15),
    "後天晚上九點": at(2, 21),
    "今天晚上十一點": at(0, 23),
    "晚上九點": at(0, 21),
    "下午三點": at(1, 15),               # 今天下午三點已過 → 明天
    "八點": at(1, 8),                    # 20:30 時說八點 → 明天早上八點（今晚八點已過）
    "十點": at(0, 22),                   # 今晚十點比明早十點近
    "10:45": at(0, 22, 45),
    "七點一刻": at(1, 7, 15),
    "中午十二點": at(1, 12),
    "中午一點": at(1, 13),
    "凌晨兩點": at(1, 2),
    "半夜十二點": at(1, 0),
    "十分鐘後": NOW + timedelta(minutes=10),
    "半小時後": NOW + timedelta(minutes=30),
    "一個半小時後": NOW + timedelta(minutes=90),
    "兩小時後": NOW + timedelta(hours=2),
    "3分鐘後": NOW + timedelta(minutes=3),
    "星期六早上九點": at(2, 9),
    "週五晚上七點": at(1, 19),
    "下週一早上八點": at(4, 8),
    "下禮拜三下午兩點": at(6, 14),
    "二十三點": at(0, 23),
    "七點零五分": at(1, 7, 5),
    "早上十點二十": at(1, 10, 20),
    "傍晚六點": at(1, 18),
}
for text, want in TIMES.items():
    w = timeparse.parse(text, NOW)
    check(f"time {text}", w.at if w else None, want)
check("time none", timeparse.parse("叫我起床", NOW), None)
check("number 二十三", timeparse.number("二十三"), 23)
check("number 十五", timeparse.number("十五"), 15)
check("number 兩", timeparse.number("兩"), 2)
check("describe", timeparse.describe(at(1, 7), NOW), "明天早上 07:00")

# ── 意圖 ──
ctx = intents.Context(last_device=("ac", "客廳"), now=NOW)
CASES = [
    # 換頁
    ("幫我看看客廳", "nav", {"page": "monitor"}), ("賈維斯，幫我看看客廳。", "nav", {"page": "monitor"}),
    ("打開雲監視器", "nav", {"page": "monitor"}), ("雲端硬碟", "nav", {"page": "drive"}),
    ("幫我找照片", "nav", {"page": "drive"}), ("進入文書處理", "nav", {"page": "docs"}),
    ("打開智慧管家", "nav", {"page": "butler"}), ("回主畫面", "nav", {"page": "home"}),
    ("回到首頁", "nav", {"page": "home"}), ("進入待機", "nav", {"page": "standby"}),
    ("切換到雲端硬碟頁面", "nav", {"page": "drive"}),
    # 介面
    ("返回", "back", {}), ("大聲一點", "volume", {"dir": "up"}), ("聲音小一點", "volume", {"dir": "down"}),
    ("靜音", "volume", {"dir": "mute"}), ("打開設定", "settings", {"open": True}), ("關閉設定", "settings", {"open": False}),
    ("沒事了", "end", {}), ("安靜", "stop_speaking", {}),
    # 音量
    ("調大音量", "volume", {"dir": "up"}), ("提高音量", "volume", {"dir": "up"}), ("把音量調大一點", "volume", {"dir": "up"}),
    ("大聲點", "volume", {"dir": "up"}), ("聲音太小了", "volume", {"dir": "up"}), ("音量调大", "volume", {"dir": "up"}),
    ("降低音量", "volume", {"dir": "down"}), ("調小音量", "volume", {"dir": "down"}), ("小聲點", "volume", {"dir": "down"}),
    ("太大聲了", "volume", {"dir": "down"}), ("取消靜音", "volume", {"dir": "unmute"}), ("關掉聲音", "volume", {"dir": "mute"}),
    ("音量調到最大", "volume", {"dir": "set", "level": 100}), ("音量調到最小", "volume", {"dir": "set", "level": 10}),
    ("音量調到50", "volume", {"dir": "set", "level": 50}), ("把音量調到百分之三十", "volume", {"dir": "set", "level": 30}),
    ("聲音開到七十", "volume", {"dir": "set", "level": 70}), ("音量調到5", "volume", {"dir": "set", "level": 50}),
    # 家電
    ("幫我打開客廳冷氣", "device", {"kind": "ac", "room": "客廳", "action": "on"}),
    ("客廳冷氣調到二十六度", "device", {"kind": "ac", "room": "客廳", "action": "set", "value": 26}),
    ("賈維斯，客廳冷氣調到二十六度。", "device", {"kind": "ac", "room": "客廳", "action": "set", "value": 26}),
    ("冷氣設定25度", "device", {"kind": "ac", "room": None, "action": "set", "value": 25}),
    ("再降低兩度", "device", {"kind": "ac", "room": "客廳", "action": "down", "value": 2}),
    ("冷氣調高一度", "device", {"kind": "ac", "room": None, "action": "up", "value": 1}),
    ("有點熱，冷一點", "device", {"kind": "ac", "room": "客廳", "action": "down", "value": 1}),
    ("關掉房間的冷氣", "device", {"kind": "ac", "room": "臥室", "action": "off"}),
    ("把燈打開", "device", {"kind": "light", "room": None, "action": "on"}),
    ("關電視", "device", {"kind": "tv", "room": None, "action": "off"}),
    ("冷氣切換成除濕", "device", {"kind": "ac", "room": None, "action": "mode", "value": "dry"}),
    ("冷氣開著嗎", "device_status", {"kind": "ac", "room": None}),
    ("關閉所有家電", "all_off", {}), ("幫我把全部家電關掉", "all_off", {}),
    # 天氣
    ("明天高雄天氣如何？", "weather", {"place": "高雄", "day": 1}), ("今天天氣怎麼樣", "weather", {"place": "高雄", "day": 0}),
    ("台北後天會不會下雨", "weather", {"place": "台北", "day": 2}), ("臺中市明天天氣", "weather", {"place": "台中", "day": 1}),
    ("東京明天天氣如何", "weather", {"place": "東京", "day": 1}), ("外面冷不冷", "weather", {"place": "高雄", "day": 0}),
    ("我想知道明天墾丁會不會很熱", "weather", {"place": "墾丁", "day": 1}),
    ("後天去花蓮要不要帶外套", "weather", {"place": "花蓮", "day": 2}),
    ("外頭現在在下雨嗎", "weather", {"place": "高雄", "day": 0}),
    ("把電燈都熄掉", "device", {"kind": "light", "room": None, "action": "off"}),
    ("幫我把客廳弄涼一點", "device", {"kind": "ac", "room": "客廳", "action": "down", "value": 1}),
    ("把房間弄暖一點", "device", {"kind": "ac", "room": "臥室", "action": "up", "value": 1}),
    ("弄涼快一點", "device", {"kind": "ac", "room": "客廳", "action": "down", "value": 1}),
    # 文件
    ("幫我製作一份關於電動車的研究報告", "report", {"topic": "電動車"}), ("寫一份台灣半導體產業的報告", "report", {"topic": "台灣半導體產業"}),
    ("幫我做研究報告", "report_need_topic", {}), ("打開剛剛的報告", "report_open", {}),
    ("幫我整理會議紀錄", "minutes", {}),
    # 鬧鐘清單
    ("取消所有鬧鐘", "alarm_cancel", {}), ("我有哪些鬧鐘", "alarm_list", {}), ("幫我設鬧鐘", "alarm_need_time", {}),
    # 附近美食
    ("附近有什麼好吃的", "places", {"keyword": "", "place": None}), ("推薦附近美食", "places", {"keyword": "", "place": None}),
    ("附近的餐廳", "places", {"keyword": "", "place": None}), ("附近有沒有咖啡廳", "places", {"keyword": "咖啡", "place": None}),
    ("附近有沒有早餐", "places", {"keyword": "早餐", "place": None}), ("附近有沒有拉麵", "places", {"keyword": "拉麵", "place": None}),
    ("台中車站附近美食", "places", {"keyword": "", "place": "台中車站"}),
    ("幫我找高雄火車站附近的拉麵", "places", {"keyword": "拉麵", "place": "高雄火車站"}),
    ("我在台北車站，附近有什麼好吃的？", "places", {"keyword": "", "place": "台北車站"}),
    ("我家附近有什麼早餐店", "places", {"keyword": "早餐", "place": None}),
    ("這附近哪裡可以吃飯", "places", {"keyword": "", "place": None}),
    ("賈維斯，附近有沒有火鍋店", "places", {"keyword": "火鍋", "place": None}),
    ("附近有什麼宵夜", "places", {"keyword": "宵夜", "place": None}),
    ("推薦西門町一帶的美食", "places", {"keyword": "", "place": "西門町"}),
    ("哪裡有好吃的牛肉麵", "places", {"keyword": "牛肉麵", "place": None}),
    ("高雄哪裡有好吃的", "places", {"keyword": "", "place": "高雄"}),
    ("幫我找咖啡廳", "places", {"keyword": "咖啡", "place": None}), ("推薦一家餐廳", "places", {"keyword": "", "place": None}),
]
for text, kind, args in CASES:
    got = intents.match(text, ctx)
    check(f"intent {text}", (got.kind, got.args) if got else None, (kind, args))

# 鬧鐘（時間另外比對）
for text, want_at, label, kind in [("明天早上七點叫我起床", at(1, 7), "起床", "alarm"),
                                   ("十分鐘後提醒我關火", NOW + timedelta(minutes=10), "關火", "reminder"),
                                   ("提醒我明天下午三點開會", at(1, 15), "開會", "reminder"),
                                   ("再幫我設定八點的提醒", at(1, 8), "提醒", "reminder"),
                                   ("設定七點的鬧鐘", at(1, 7), "", "alarm"),
                                   ("明天六點半記得把我叫起來", at(1, 6, 30), "起床", "alarm"),
                                   ("等等十點要開會，到時候跟我說一聲", at(0, 22), "開會", "reminder")]:
    got = intents.match(text, ctx)
    check(f"alarm {text} kind", got and got.kind, "alarm")
    if got and got.kind == "alarm":
        check(f"alarm {text}", (got.args["at"], got.args["label"], got.args["kind"]), (want_at, label, kind))

# 不該被腳本抓走的（交給模型）
for text in ["播放周杰倫的晴天", "晴天是誰唱的", "你好嗎", "講個笑話", "為什麼天空是藍的", "今天心情不好",
             "停止播放", "幫我查台積電股價", "冷知識", "推薦幾首歌", "我想去台北玩", "電動車有什麼優點",
             "鬧鐘是誰發明的", "報告寫好了嗎", "冷氣多少錢", "提醒是什麼意思", "天氣預報準不準啊", "寫報告有什麼技巧",
             "為什麼下雨前會很悶熱", "幫我研究一下太陽能產業，寫成一份完整的報告", "針對台灣少子化問題做個分析報告給我",
             "今天好熱喔", "拉麵怎麼煮", "附近的拉麵好吃嗎", "推薦一部美食電影", "台灣有什麼好吃的", "牛排的熱量高嗎",
             "我今天吃了拉麵", "附近有沒有加油站", "咖啡是誰發明的", "這家餐廳的歷史"]:
    got = intents.match(text, ctx)
    check(f"to model {text}", got and (got.kind, got.args), None)
for text in ["播放大聲說愛你", "播放小聲的歌", "關閉影片", "聲音一點都不清楚"]:      # 歌名裡的「大聲」不是調音量
    check(f"to model {text}", (lambda g: g and (g.kind, g.args))(intents.match(text, ctx)), None)
# 沒有剛操作過冷氣的情境時，「弄涼」要有房間才算冷氣
check("to model 把湯弄涼一點再喝", intents.match("把湯弄涼一點再喝", intents.Context(now=NOW)), None)

# 情境：確認、失敗、響鈴
check("confirm yes", intents.match("確認", intents.Context(awaiting="confirm")).kind, "confirm")
check("confirm ok", intents.match("好的", intents.Context(awaiting="confirm")).kind, "confirm")
check("confirm no", intents.match("取消", intents.Context(awaiting="confirm")).kind, "cancel")
check("confirm long = new command", intents.match("好，那幫我打開客廳冷氣", intents.Context(awaiting="confirm")).kind, "device")
check("retry", intents.match("再試一次", intents.Context(awaiting="error")).kind, "retry")
check("error cancel", intents.match("算了", intents.Context(awaiting="error")).kind, "cancel")
check("ring stop", intents.match("知道了", intents.Context(awaiting="ring")).kind, "stop_ring")
check("ring snooze", intents.match("再睡五分鐘", intents.Context(awaiting="ring")).kind, "snooze")
check("progress", intents.match("現在做到哪裡了？", intents.Context(task_running=True)).kind, "progress")
check("progress no task", intents.match("現在做到哪裡了？", intents.Context()), None)
check("progress 報告寫好了嗎", intents.match("報告寫好了嗎", intents.Context(task_running=True)).kind, "progress")

# ── 家電模擬 ──
tmp = Path(tempfile.mkdtemp())
home = Home(tmp / "home.json")
r = home.apply("ac", "客廳", "set", 26)
check("home set", (r.device["temp"], r.device["power"]), (26, True))
r = home.apply("ac", None, "down", 2)
check("home down", r.device["temp"], 24)
try:
    home.apply("ac", "客廳", "set", 40)
    failures.append("home range: no error")
except DeviceError:
    pass
home.offline = True
try:
    home.apply("light", None, "on")
    failures.append("home offline: no error")
except DeviceError as e:
    check("home offline msg", "無法連線" in str(e), True)
home.offline = False
check("home card", Home.card(home.find("ac", "客廳"))["value"], "24°C")
check("home persisted", Home(tmp / "home.json").find("ac", "客廳")["temp"], 24)
home.apply("light", "客廳", "on")
check("all off", home.all_off(), ["客廳冷氣", "客廳燈"])

# ── 鬧鐘 ──
al = Alarms(tmp / "alarms.json")
al.add(NOW + timedelta(minutes=1), "測試", "reminder")
al.add(NOW + timedelta(hours=2), "", "alarm")
check("alarm not yet", al.due(NOW), [])
check("alarm due", [a["label"] for a in al.due(NOW + timedelta(minutes=1))], ["測試"])
check("alarm left", len(Alarms(tmp / "alarms.json").upcoming()), 1)
check("alarm too late skipped", al.due(NOW + timedelta(hours=4)), [])

# ── 天氣（不連網的部分） ──
check("wx code", describe_code(2), ("晴時多雲", "partly"))
check("wx normalize", normalize("臺北市"), "台北")
check("wx find", find_city("明天墾丁會下雨嗎"), "墾丁")

# ── 附近美食（不連網的部分） ──
check("places kind 咖啡廳", places.resolve("咖啡廳")["label"], "咖啡")
check("places kind 日本料理", places.resolve("日本料理")["label"], "日式")
check("places kind generic", places.resolve("好吃的餐廳")["label"], "")
check("places kind night", (places.resolve("宵夜")["label"], places.resolve("宵夜")["night"]), ("", True))
check("places kind name", places.resolve("臭豆腐")["names"], ["臭豆腐"])
THU = datetime(2026, 11, 26, 12, 0)                 # 星期四中午
check("hours simple", places.open_now("Mo-Su 11:00-21:00", THU), True)
check("hours closed day", places.open_now("Mo-We 11:00-21:00; Th off", THU), False)
check("hours split", places.open_now("Mo-Fr 06:00-10:30,17:00-22:00", THU), False)
check("hours past midnight", places.open_now("Mo-Su 18:00-02:00", datetime(2026, 11, 27, 1, 30)), True)
check("hours 24/7", places.open_now("24/7", THU), True)
check("hours unknown", places.open_now("sunrise-sunset", THU), None)
check("hours today", places.today_hours("Mo-Fr 07:00-14:00; Sa,Su 08:00-15:00", THU), "07:00–14:00")
check("dist m", places.distance_text(123), "120 公尺")
check("dist km", places.distance_text(1530), "1.5 公里")
fake = {"by": "city", "where": "高雄", "radius": 500, "spec": places.resolve(""), "items": [
    {"name": "阿明小吃", "lat": 22.62, "lon": 120.30, "amenity": "fast_food", "cuisine": ["taiwanese"], "hours": "Mo-Su 10:00-20:00",
     "address": "高雄市新興區中正三路1號", "dist": 180.0, "open": True},
    {"name": "好咖啡", "lat": 22.63, "lon": 120.31, "amenity": "cafe", "cuisine": [], "hours": "", "address": "", "dist": 420.0, "open": None}]}
shown = places.present(fake, "", THU)
check("places overlay", (shown["overlay"]["kind"], len(shown["overlay"]["items"]), shown["overlay"]["items"][0]["kind"]),
      ("list", 2, "台式"))
check("places spoken", shown["spoken"], "我不知道你的位置，先用高雄市區找。高雄市區的美食，推薦：阿明小吃、好咖啡。畫面上列出 2 家。")
check("places text names", "1. 阿明小吃（台式，180 公尺，營業中）" in shown["text"] and "2. 好咖啡（咖啡廳，420 公尺）" in shown["text"], True)
check("places map url address", shown["overlay"]["items"][0]["url"].startswith("https://www.google.com/maps/search/?api=1&query="), True)
check("places map url point", shown["overlay"]["items"][1]["url"].endswith("/@22.630000,120.310000,18z"), True)
check("places none", places.present({**fake, "items": []}, "瀏覽器沒有允許取得位置")["overlay"]["kind"], "answer")

# ── 音樂／影片（桌面版 JOBS：程式內建搜尋＋畫面裡的播放卡；搜尋用假的，不連網）──
from app import media  # noqa: E402
from app.jobs import music as jmusic  # noqa: E402

sent = []
calls = []
fake_results = {
    "youtube": [{"platform": "youtube", "id": f"y{i}", "title": f"YT {i}", "duration": d, "thumb": "", "embed": "", "page": ""}
                for i, d in enumerate([3600, None, 250, 200, 30, 900, 240])],
    "bilibili": [{"platform": "bilibili", "id": "BV1", "title": "B 1", "duration": 260, "thumb": "", "embed": "e", "page": "p"}],
    "youku": [],
}
real_search = media.search


def fake_search(platform, query, count=10):
    calls.append(platform)
    if platform == "youku" and query == "壞":
        raise RuntimeError("down")
    return fake_results[platform]


media.search = fake_search
try:
    m = jmusic.WebMusic(sent.append, {"video_platform": "auto"})
    m.client = {"tz": "Asia/Taipei", "lang": "zh-TW"}
    check("music name", m.name, "yt_music")
    check("music no external script", (m.check(), m.problem), (None, None))
    check("music triggered", (m.triggered("播放周杰倫的晴天"), m.triggered("今天天氣如何")), (True, False))
    reply = m.run({"mode": "song", "query": "晴天"})
    check("music play reply", reply, "正在用 YouTube 播放：YT 2")
    play = sent[-1]
    check("music play msg", (play["op"], play["platform"], play["mode"], [i["id"] for i in play["items"]]),
          ("play", "youtube", "video", ["y2", "y3", "y4", "y6", "y0"]))       # 單曲長度（30 秒～12 分）排前面、最多 5 個
    check("music playing", (m.playing(), m.speech_hint() != ""), (True, True))
    check("music quick pause", m.quick("暫停一下"), "pause")
    check("music quick stop", (m.quick("關閉影片"), m.quick("停"), m.quick("今天停車要多少錢")), ("stop", "stop", None))
    check("music quick resume needs pause", m.quick("繼續播放"), None)
    check("music wake pause", (m.call("pause", "wake"), sent[-1]["op"], m.paused_by), (True, "pause", "wake"))
    check("music late playing report ignored", (m.on_client("playing", {}), m.paused_by), (None, "wake"))
    check("music wake resume", (m.call("resume", "wake"), sent[-1]["op"], m.state), (True, "resume", "playing"))
    m.pause("user")
    check("music user pause not auto-resumed", m.call("resume", "wake"), False)
    check("music quick resume", m.quick("繼續播放"), "resume")
    check("music resume", m.run({"mode": "resume", "query": ""}), "已繼續播放。")
    check("music card paused", (m.on_client("paused", {}), m.paused_by), (None, "user"))
    m.resume("user")
    note = m.on_client("error", {"code": 150})
    check("music error falls back", note, "YouTube 的影片不能在這裡播放，改用 Bilibili 試試看。")
    for _ in range(50):
        if sent[-1].get("platform") == "bilibili":
            break
        time.sleep(0.05)
    check("music fallback play", (sent[-1]["op"], sent[-1]["platform"], m.state), ("play", "bilibili", "playing"))
    check("music closed", (m.on_client("closed", {}), m.playing(), m.quick("停止播放")), (None, False, None))
    check("music stop idle", m.run({"mode": "stop", "query": ""}), "目前沒有在播放音樂或影片。")
    m.settings["video_platform"] = "youku"                  # 桌面版不用優酷：當成自動
    calls.clear()
    check("music youku skipped", (m.run({"mode": "artist", "query": "五月天"}), calls), ("正在用 YouTube 播放：YT 2", ["youtube"]))
    fake_results["bilibili"], saved = [], fake_results["bilibili"]
    m.settings["video_platform"] = "bilibili"               # Bilibili 找不到 → YouTube
    check("music bili empty", m.run({"mode": "artist", "query": "五月天"}), "（Bilibili 找不到，改用 YouTube）正在用 YouTube 播放：YT 2")
    fake_results["youtube"], saved_yt = [], fake_results["youtube"]
    check("music none", m.run({"mode": "song", "query": "沒有"}), "在 Bilibili、YouTube 都找不到「沒有」。")
    fake_results["bilibili"], fake_results["youtube"] = saved, saved_yt
    m.client = {"tz": "Asia/Shanghai", "lang": "zh-CN"}
    m.settings["video_platform"] = "auto"
    calls.clear()
    m.run({"mode": "song", "query": "壞"})
    check("music china order", calls[:1], ["bilibili"])
    check("music stop", (m.run({"mode": "stop", "query": ""}), sent[-1]["op"]), ("已停止播放。", "stop"))
    check("music empty query", m.run({"mode": "song", "query": ""}), "沒有說要播放哪首歌、哪位歌手或哪個影片。")
finally:
    media.search = real_search
check("platform order tw", media.platform_order("auto", False), ["youtube", "bilibili", "youku"])
check("platform order cn", media.platform_order("auto", True), ["youku", "bilibili", "youtube"])
check("in china", (media.in_china("Asia/Shanghai"), media.in_china("Asia/Taipei"), media.in_china("", "zh-CN")), (True, False, True))

total = len(TIMES) + len(CASES) + 60
print("\n".join(failures) if failures else "all passed")
print(f"{len(failures)} failures")
sys.exit(1 if failures else 0)
