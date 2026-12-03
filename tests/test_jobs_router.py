"""JOBS 工具路由（模型）準確率：腳本規則抓不到的說法，交給模型判斷要不要用哪個工具、參數是什麼。

需要模型（會自己啟動 llama-server）。
執行：.venv\\Scripts\\python.exe tests\\test_jobs_router.py [0.8b|2b|4b] [auto|vulkan|cpu]
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
import app.paths as paths  # noqa: E402

paths.DATA = Path(tempfile.mkdtemp(prefix="localchat_router_"))
import app.engine as engine_mod  # noqa: E402
engine_mod.DATA = paths.DATA
from app.engine import LlamaEngine  # noqa: E402
from app.jobs import intents  # noqa: E402
from app.jobs.tools import TOOLS  # noqa: E402
from app.skills import Skills  # noqa: E402

if len(sys.argv) > 1:
    config.MODEL = sys.argv[1]

# (說法, 預期工具, 預期參數的部分內容)；工具 None＝不該用工具
CASES = [
    ("外頭現在在下雨嗎", "jobs_weather", {}),
    ("我想知道明天墾丁會不會很熱", "jobs_weather", {"day": "明天"}),
    ("後天去花蓮要不要帶外套", "jobs_weather", {"day": "後天"}),
    ("明天六點半記得把我叫起來", "jobs_alarm", {"kind": "alarm"}),
    ("等等三點要開會，到時候跟我說一聲", "jobs_alarm", {}),
    ("把電燈都熄掉", "jobs_device", {"device": "light", "action": "off"}),
    ("房間有點悶，冷氣開起來", "jobs_device", {"device": "ac", "action": "on"}),
    ("幫我把客廳弄涼一點", "jobs_device", {"device": "ac", "action": "down"}),
    ("我想看一下門口的即時影像", "jobs_navigate", {"page": "monitor"}),
    ("帶我去存照片的地方", "jobs_navigate", {"page": "drive"}),
    ("我要寫東西，開文書那個功能", "jobs_navigate", {"page": "docs"}),
    ("幫我研究一下太陽能產業，寫成一份完整的報告", "jobs_report", {}),
    ("針對台灣少子化問題做個分析報告給我", "jobs_report", {}),
    ("把我剛剛複製的會議內容整理一下", "jobs_minutes", {}),
    # 不該用工具（雖然有觸發詞）
    ("天氣預報準不準啊", None, {}),
    ("冷氣一台大概多少錢", None, {}),
    ("為什麼下雨前會很悶熱", None, {}),
    ("寫報告有什麼技巧", None, {}),
    ("我家的燈泡是什麼牌子比較好", None, {}),
    ("你覺得監視器會侵犯隱私嗎", None, {}),
    ("會議要怎麼開比較有效率", None, {}),
    ("今天好熱喔", None, {}),
]

CASES += [
    ("明天高雄天氣如何", "jobs_weather", {"day": "明天"}),
    ("客廳冷氣調到二十六度", "jobs_device", {"device": "ac", "action": "set"}),
    ("幫我看看客廳", "jobs_navigate", {"page": "monitor"}),
    ("幫我製作一份關於電動車的研究報告", "jobs_report", {}),
    ("十分鐘後提醒我關火", "jobs_alarm", {"kind": "reminder"}),
    ("晴天是誰唱的", None, {}),
    ("講個笑話給我聽", None, {}),
]

# 附近美食：規則抓「附近＋吃的」，其他說法交給模型
CASES += [
    ("附近有什麼好吃的", "jobs_places", {}),
    ("台中車站附近有沒有拉麵", "jobs_places", {"keyword": "拉麵", "place": "台中車站"}),
    ("晚餐不知道要吃什麼，幫我找找看", "jobs_places", {}),
    ("肚子好餓，想吃火鍋，有推薦的店嗎", "jobs_places", {}),
    ("拉麵的湯頭怎麼熬比較好吃", None, {}),
    ("你最喜歡吃什麼", None, {}),
]

# 規則（intents）的結果換成工具的說法，才能和模型的判斷放在一起比
KIND_TOOL = {"weather": "jobs_weather", "alarm": "jobs_alarm", "alarm_need_time": "jobs_alarm", "device": "jobs_device",
             "all_off": "jobs_device", "device_status": "jobs_device", "nav": "jobs_navigate", "report": "jobs_report",
             "report_need_topic": "jobs_report", "minutes": "jobs_minutes", "places": "jobs_places"}
DAY_NAME = {0: "今天", 1: "明天", 2: "後天", 3: "大後天"}


def from_rule(intent):
    a = intent.args
    args = {"page": a.get("page"), "day": DAY_NAME.get(a.get("day")), "kind": a.get("kind")}
    if intent.kind in ("device", "all_off"):
        args = {"device": "all" if intent.kind == "all_off" else a.get("kind"), "action": a.get("action", "off")}
    if intent.kind == "places":
        args = {"keyword": a.get("keyword", ""), "place": a.get("place") or ""}
    return KIND_TOOL.get(intent.kind, intent.kind), {k: v for k, v in args.items() if v is not None}, a


skills = Skills(Path(tempfile.mkdtemp()))       # 不載入外掛技能，只測 JOBS 內建工具
for tool in TOOLS:
    skills.add(tool)
skills.check()
eng = LlamaEngine(backend=sys.argv[2] if len(sys.argv) > 2 else None)
eng.start()
print("model", config.MODEL, "backend", eng.backend)
system = {"role": "system", "content": config.DEFAULT_SYSTEM_PROMPT.format(name=config.APP_NAME)}
right, by_rule, model_right, model_total = 0, 0, 0, 0
model_ms = []
for text, want, args in CASES:
    t0 = time.perf_counter()
    intent = intents.match(text)
    if intent is not None:                      # 程式實際的順序：規則先，抓不到才問模型
        by_rule += 1
        name, arguments, raw = from_rule(intent)
        via = "規則"
    else:
        got = skills.decide(eng, [system, {"role": "user", "content": text}], text)
        name, arguments = (got[0].name, got[1]) if got else (None, {})
        raw, via = arguments, "模型"
    ms = 1000 * (time.perf_counter() - t0)
    ok = name == want and all(arguments.get(k) == v for k, v in args.items())
    right += ok
    if via == "模型":
        model_total += 1
        model_right += ok
        model_ms.append(ms)
    print(f"{'OK ' if ok else 'BAD'} {via} {ms:5.0f} ms  {text}  ->  {name} {raw}")
avg = sum(model_ms) / len(model_ms) if model_ms else 0
print(f"\n{config.MODEL}（{eng.backend}）: 整體 {right}/{len(CASES)}（規則處理 {by_rule} 句；"
      f"模型處理 {model_right}/{model_total}，平均判斷 {avg:.0f} ms）")
eng.stop()
