"""JOBS 內建工具：腳本抓不到的說法，交給模型的工具判斷（app/skills.py 的 request-first JSON 步驟）。

這些工具自己不做事，只把模型填好的參數轉成 Intent 交回主程式（handoff），
由 host.py 用跟腳本一樣的流程執行並顯示畫面，避免兩套邏輯。
"""
from . import timeparse
from .intents import Intent

DAY_WORDS = {"今天": 0, "明天": 1, "後天": 2, "大後天": 3}


class Tool:
    def __init__(self, name, title, description, triggers, guide, parameters, build):
        self.name, self.title, self.description = name, title, description
        self.triggers = [t.lower() for t in triggers]
        self.guide, self.parameters, self.build = guide, parameters, build
        self.problem = None

    def check(self):
        pass

    def triggered(self, text: str) -> bool:
        text = text.lower()
        return any(t in text for t in self.triggers)

    def run(self, arguments: dict):
        try:
            intent = self.build(arguments or {})
        except Exception as e:
            return f"執行失敗：{e}"
        return {"text": "", "handoff": intent}

    def call(self, hook: str, *args):
        return None


def _alarm(a: dict) -> Intent:
    when = timeparse.parse(str(a.get("time", "")))
    if when is None:
        return Intent("alarm_need_time")
    kind = a.get("kind") if a.get("kind") in ("alarm", "reminder") else "alarm"
    label = str(a.get("label", "")).strip() or ("提醒" if kind == "reminder" else "")
    return Intent("alarm", {"at": when.at, "label": label, "kind": kind, "relative": when.relative})


def _device(a: dict) -> Intent:
    kind, action = a.get("device"), a.get("action")
    if kind == "all":
        return Intent("all_off") if action == "off" else Intent("nav", {"page": "butler"})
    value = a.get("value") or None
    return Intent("device", {"kind": kind, "room": a.get("room") or None, "action": action,
                             "value": int(value) if value else (1 if action in ("up", "down") else None)})


TOOLS = [
    Tool("jobs_navigate", "切換畫面", "切換這個介面的畫面：四大功能頁、主畫面或待機畫面。",
         ["監視", "監控", "攝影", "鏡頭", "影像", "門口", "客廳", "家裡", "雲端", "硬碟", "照片", "相簿", "文書", "文件",
          "管家", "首頁", "主畫面", "畫面", "頁面", "待機", "切換", "回到", "看一下"],
         "使用者要看某個功能、換到某個畫面時使用。\n"
         "- monitor：雲監視器（看客廳、家裡、門口、攝影機畫面）\n- drive：雲端硬碟（照片、相簿、檔案）\n"
         "- docs：文書處理（寫文件）\n- butler：智慧管家（家電總覽）\n- home：主畫面\n- standby：待機畫面\n"
         "不要用在：問這些功能是什麼、怎麼用。",
         {"type": "object", "additionalProperties": False, "required": ["page"],
          "properties": {"page": {"type": "string", "enum": ["monitor", "drive", "docs", "butler", "home", "standby"]}}},
         lambda a: Intent("nav", {"page": a.get("page", "home")})),
    Tool("jobs_weather", "查天氣", "查某個地方今天到大後天的天氣（真實資料）。",
         ["天氣", "下雨", "氣溫", "溫度", "冷", "熱", "傘", "外套", "穿", "出門", "颱風", "太陽", "晴"],
         "使用者想知道天氣、會不會下雨、冷不冷時使用。place 填地名（沒說就留空字串），day 填今天／明天／後天／大後天。",
         {"type": "object", "additionalProperties": False, "required": ["place", "day"],
          "properties": {"place": {"type": "string"}, "day": {"type": "string", "enum": list(DAY_WORDS)}}},
         lambda a: Intent("weather", {"place": a.get("place") or None, "day": DAY_WORDS.get(a.get("day"), 0)})),
    Tool("jobs_alarm", "鬧鐘提醒", "設定鬧鐘或提醒。",
         ["鬧鐘", "叫我", "叫醒", "提醒", "起床", "記得", "通知我", "跟我說", "告訴我", "說一聲", "到時候", "點要", "點的", "點鐘", "點半", "點提醒", "點叫"],
         "使用者要你在某個時間叫他或提醒他時使用。time 照使用者的原話填時間（例如「明天早上七點」「十分鐘後」），"
         "label 填要提醒的事（沒有就空字串），kind：叫醒用 alarm，提醒做某件事用 reminder。",
         {"type": "object", "additionalProperties": False, "required": ["time", "label", "kind"],
          "properties": {"time": {"type": "string"}, "label": {"type": "string"},
                         "kind": {"type": "string", "enum": ["alarm", "reminder"]}}},
         _alarm),
    Tool("jobs_device", "控制家電", "控制家裡的冷氣、燈、電視、風扇、除濕機、空氣清淨機。",
         ["冷氣", "空調", "燈", "電視", "風扇", "除濕", "清淨", "家電", "電器", "度", "溫度", "涼", "熱", "冷"],
         "使用者要開關或調整家電時使用。device：ac 冷氣、light 燈、tv 電視、fan 風扇、dehumidifier 除濕機、"
         "purifier 空氣清淨機、all 全部家電；room：客廳、臥室、書房、廚房或空字串；action：on 開、off 關、"
         "set 設定溫度、up 調高、down 調低；value：溫度或要調幾度，不需要時填 0。\n"
         "不要用在：只是聊到天氣冷熱、或問家電怎麼用。",
         {"type": "object", "additionalProperties": False, "required": ["device", "room", "action", "value"],
          "properties": {"device": {"type": "string", "enum": ["ac", "light", "tv", "fan", "dehumidifier", "purifier", "all"]},
                         "room": {"type": "string", "enum": ["客廳", "臥室", "書房", "廚房", ""]},
                         "action": {"type": "string", "enum": ["on", "off", "set", "up", "down"]},
                         "value": {"type": "integer"}}},
         _device),
    Tool("jobs_report", "研究報告", "上網查資料（可用時）並寫一份研究報告存成檔案，需要一到兩分鐘。",
         ["報告", "研究", "調查", "分析", "整理一份", "寫一份"],
         "使用者要你製作、撰寫研究報告或分析報告時使用。topic 填報告主題。"
         "不要用在：只是問問題、要你簡單解釋、問怎麼寫報告或寫報告的技巧。",
         {"type": "object", "additionalProperties": False, "required": ["topic"],
          "properties": {"topic": {"type": "string"}}},
         lambda a: Intent("report", {"topic": a["topic"]}) if str(a.get("topic", "")).strip() else Intent("report_need_topic")),
    Tool("jobs_minutes", "會議紀錄", "把剪貼簿裡的會議內容整理成重點、決議與待辦，存成檔案。",
         ["會議", "紀錄", "記錄", "逐字稿"],
         "使用者要你整理會議紀錄、會議重點時使用。",
         {"type": "object", "additionalProperties": False, "properties": {}},
         lambda a: Intent("minutes")),
    Tool("jobs_places", "附近美食", "查使用者附近（或某個地點附近）真實存在的餐廳、小吃、咖啡廳，在畫面上列出店名與距離。",
         ["附近", "周邊", "美食", "餐廳", "好吃", "吃的", "吃什麼", "小吃", "咖啡", "早餐", "午餐", "晚餐", "宵夜", "消夜",
          "拉麵", "火鍋", "餓", "吃飯"],
         "使用者想找可以去吃的店家時使用，例如「附近有什麼好吃的」「晚餐不知道吃什麼，幫我找找」「台中車站附近有沒有拉麵」。"
         "這是要你現在去查店家，request 填 true。\n"
         "keyword 填想吃的種類（例如 拉麵、咖啡、早餐、火鍋、宵夜；沒指定就空字串），"
         "place 填地點（例如 台中車站；沒說地點、或說「附近」「這裡」「我家附近」就空字串）。\n"
         "不要用在：問某道菜怎麼做、熱量、由來，或只是聊到吃的。",
         {"type": "object", "additionalProperties": False, "required": ["keyword", "place"],
          "properties": {"keyword": {"type": "string"}, "place": {"type": "string"}}},
         lambda a: Intent("places", {"keyword": str(a.get("keyword") or "").strip(),
                                     "place": str(a.get("place") or "").strip() or None})),
]
