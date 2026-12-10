#!/usr/bin/env python3
"""鬧鐘工具：alarm_set / alarm_list / alarm_cancel（由 exec.args 的第一個參數選擇）。

鬧鐘存在 $JOBS_DATA_DIR/alarms.json。本腳本只負責「記錄」，到時間響鈴是 agent 的工作
（agent 讀同一個檔案排程，格式見 SKILL.md）。協定見 skills/SPEC.md §4。

測試用：環境變數 JOBS_NOW（ISO 8601，例如 2026-12-09T22:00）可固定「現在時間」。
"""
from __future__ import annotations

import json
import os
import re
import sys
import traceback
import uuid
from datetime import date, datetime, timedelta

STORE_VERSION = 1
STORE_FILE = "alarms.json"
TIME_RE = re.compile(r"^([01]?\d|2[0-3])[:：]([0-5]\d)$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEKDAYS = "一二三四五六日"
KEEP_PAST = timedelta(hours=1)  # 過期超過這段時間的鬧鐘在寫入時清掉


class ToolError(Exception):
    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def read_params() -> dict:
    raw = sys.stdin.buffer.read().decode("utf-8-sig").strip()
    if not raw:
        return {}
    try:
        params = json.loads(raw.splitlines()[0])
    except json.JSONDecodeError as e:
        raise ToolError(f"參數不是合法的 JSON：{e}") from e
    if not isinstance(params, dict):
        raise ToolError("參數必須是 JSON 物件")
    return params


def now() -> datetime:
    fixed = os.environ.get("JOBS_NOW")
    if fixed:
        return datetime.fromisoformat(fixed).replace(tzinfo=None)
    return datetime.now().replace(microsecond=0)


def data_dir() -> str:
    path = os.environ.get("JOBS_DATA_DIR") or os.path.join(
        os.environ.get("JOBS_SKILL_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".data")
    os.makedirs(path, exist_ok=True)
    return path


# ---------- 儲存 ----------

def store_path() -> str:
    return os.path.join(data_dir(), STORE_FILE)


def load_alarms() -> list[dict]:
    try:
        with open(store_path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ToolError(f"鬧鐘資料檔損毀：{e}") from e
    alarms = data.get("alarms") if isinstance(data, dict) else None
    return alarms if isinstance(alarms, list) else []


def save_alarms(alarms: list[dict]) -> None:
    cutoff = now() - KEEP_PAST
    alarms = [a for a in alarms if datetime.fromisoformat(a["at"]) >= cutoff]
    alarms.sort(key=lambda a: a["at"])
    tmp = store_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": STORE_VERSION, "alarms": alarms}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, store_path())


# ---------- 顯示用文字 ----------

def period_word(hour: int) -> str:
    if hour < 5:
        return "凌晨"
    if hour < 11:
        return "早上"
    if hour < 12:
        return "上午"  # 11:04 不是「中午」
    if hour < 13:
        return "中午"
    if hour < 18:
        return "下午"
    return "晚上"


def day_word(d: date, today: date) -> str:
    delta = (d - today).days
    if delta == 0:
        return "今天"
    if delta == 1:
        return "明天"
    if delta == 2:
        return f"後天（{d.month}月{d.day}日）"
    if delta == 3:
        return f"大後天（{d.month}月{d.day}日）"
    return f"{d.month}月{d.day}日（週{WEEKDAYS[d.weekday()]}）"


def caption_for(at: datetime) -> str:
    return f"{day_word(at.date(), now().date())}{period_word(at.hour)}"


def describe(alarm: dict) -> str:
    # 不放內部 id：模型會照抄給使用者看；取消改用時間／「剛剛那個」指定
    at = datetime.fromisoformat(alarm["at"])
    text = f"{caption_for(at)} {at:%H:%M}"
    return text + (f"：{alarm['label']}" if alarm.get("label") else "")


def after_midnight_tomorrow(at: datetime) -> bool:
    """凌晨（0～5 點）說「明天早上」：熬夜的人常常是指再過幾小時的「今天早上」，要講清楚日期。"""
    current = now()
    return current.hour < 5 and at.date() == current.date() + timedelta(days=1) and at.hour < 12


# ---------- 工具 ----------

IN_DAYS_RE = re.compile(r"^in_([0-9]{1,2})_days$")
DAY_CODES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def resolve_at(time_str: str, day: str | None) -> datetime:
    m = TIME_RE.match(time_str.strip())
    if not m:
        raise ToolError("time 必須是 24 小時制 HH:MM，例如 07:00 或 19:30")
    hour, minute = int(m.group(1)), int(m.group(2))
    current = now()
    today = current.date()
    if day in (None, ""):
        at = datetime.combine(today, datetime.min.time()).replace(hour=hour, minute=minute)
        return at if at > current else at + timedelta(days=1)  # 沒指定日期：下一次出現的時間
    if day == "today":
        target = today
    elif day == "tomorrow":
        target = today + timedelta(days=1)
    elif day == "day_after_tomorrow":
        target = today + timedelta(days=2)
    elif IN_DAYS_RE.match(day):
        # 「大後天」＝in_3_days、「五天後」＝in_5_days
        target = today + timedelta(days=int(IN_DAYS_RE.match(day).group(1)))
    elif day.removeprefix("next_") in DAY_CODES:
        # 「週一」→ 最近的週一（今天是週一且時間還沒到就是今天）；「下週一」→ 下一週的週一
        wd = DAY_CODES.index(day.removeprefix("next_"))
        if day.startswith("next_"):
            monday_next_week = today + timedelta(days=7 - today.weekday())
            target = monday_next_week + timedelta(days=wd)
        else:
            target = today + timedelta(days=(wd - today.weekday()) % 7)
            candidate = datetime.combine(target, datetime.min.time()).replace(hour=hour, minute=minute)
            if candidate <= current:
                target += timedelta(days=7)
    elif DATE_RE.match(day):
        try:
            target = date.fromisoformat(day)
        except ValueError as e:
            raise ToolError(f"日期不存在：{day}") from e
    else:
        raise ToolError("day 必須是 today、tomorrow、day_after_tomorrow（後天）、in_N_days（N 天後，大後天＝in_3_days）、mon～sun、next_mon～next_sun 或 YYYY-MM-DD")
    at = datetime.combine(target, datetime.min.time()).replace(hour=hour, minute=minute)
    if at <= current:
        raise ToolError(f"{day_word(target, today)} {hour:02d}:{minute:02d} 已經過了，請改設其他時間")
    return at


def alarm_set(params: dict) -> dict:
    label = params.get("label")
    label = label.strip() if isinstance(label, str) and label.strip() else None
    # 「設一個鬧鐘叫晚餐」→ 名稱是「晚餐」，不是「叫晚餐」
    if label:
        label = re.sub(r"^(叫做|叫作|名稱是|叫我|叫)\s*", "", label).strip() or None
    # 模型常把時間當名稱（「早上7點」），卡片就變成「明天早上・早上7點 07:00」
    if label and re.fullmatch(r"(今天|明天|後天)?(凌晨|早上|上午|中午|下午|晚上|半夜)?\s*[0-9０-９一二三四五六七八九十兩]+\s*(點|:|：)?\s*([0-9０-９一二三四五六七八九十]+分?|半|整)?", label):
        label = None
    if label and re.fullmatch(r"(今天|明天|後天)?(凌晨|早上|上午|中午|下午|晚上|半夜)?", label):
        label = None
    in_minutes = params.get("in_minutes")
    shift = params.get("shift_minutes")
    if shift is not None:
        # 「再延後十分鐘」：從剛剛那個鬧鐘的時間往後推，不是從現在算
        if isinstance(shift, bool) or not isinstance(shift, int) or shift == 0 or not -720 <= shift <= 720:
            raise ToolError("延後／提早的分鐘數要在 -720 到 720 之間，而且不能是 0")
        current_alarms = load_alarms()
        if not current_alarms:
            raise ToolError("目前沒有可以延後的鬧鐘")
        # 「吃藥那個延後十分鐘」：用 target_time／target_day／target_label 指定是哪一個；沒指定就是剛剛設的
        pick = {k[len("target_"):]: params[k] for k in ("target_time", "target_day", "target_label") if params.get(k)}
        if pick and not pick.get("time"):
            # 只說名稱（「吃藥那個」）：名稱符合的只有一個就是它，好幾個就請使用者說時間
            named = [a for a in current_alarms if pick.get("label", "") in (a.get("label") or "")
                     and datetime.fromisoformat(a["at"]) > now()]
            named = _day_filter(named, pick.get("day"), now())
            if len(named) != 1:
                if not named:
                    raise ToolError("找不到符合的鬧鐘")
                names = "、".join(_spoken(a) + (f"（{a['label']}）" if a.get("label") else "") for a in named)
                raise ToolError(f"有 {len(named)} 個符合的鬧鐘：{names}，要延後哪一個？")
            target = named[0]
        elif pick:
            target = find_cancel_target(current_alarms, pick)
        else:
            target = max(current_alarms, key=lambda a: a.get("created_at", ""))
        at = datetime.fromisoformat(target["at"]) + timedelta(minutes=shift)
        if at <= now():
            raise ToolError("提早之後的時間已經過了")
        params = {**params, "replace": "id:" + target["id"]}
    elif in_minutes is not None:
        # 「十分鐘後」：由工具依現在時間換算，不讓模型自己算
        if isinstance(in_minutes, bool) or not isinstance(in_minutes, int) or not 1 <= in_minutes <= 24 * 60:
            raise ToolError("幾分鐘後要在 1 到 1440 分鐘之間")
        at = (now() + timedelta(minutes=in_minutes)).replace(second=0, microsecond=0)
    else:
        time_str = params.get("time")
        if not isinstance(time_str, str):
            raise ToolError("請說出鬧鐘的時間，例如早上七點，或是幾分鐘後")
        day = params.get("day")
        if day is not None and not isinstance(day, str):
            raise ToolError("day 必須是字串")
        at = resolve_at(time_str, day)
    alarms = load_alarms()
    replaced = None
    replace = params.get("replace")
    if isinstance(replace, str) and replace.startswith("id:"):
        replaced = next((a for a in alarms if a["id"] == replace[3:]), None)
        if replaced:
            alarms.remove(replaced)
            if label is None:
                label = replaced.get("label")
    elif replace == "latest" and alarms:
        # 「改成二十分鐘後」：取代最近設定的那個，不要多出一個
        replaced = max(alarms, key=lambda a: a.get("created_at", ""))
        # 「吃藥那個改成九點」：有給名稱、最近設的那個又不是它時，改的是那個名稱的鬧鐘，
        # 不可以把最近設的「拿藥」蓋掉（第 30 輪：看醫生、拿藥的提醒因此消失）
        if label and label not in (replaced.get("label") or ""):
            same_name = [a for a in alarms if label in (a.get("label") or "")
                         and datetime.fromisoformat(a["at"]) > now()]
            if same_name:
                replaced = max(same_name, key=lambda a: a.get("created_at", ""))
        alarms.remove(replaced)
        if label is None:
            label = replaced.get("label")
    existing = next((a for a in alarms if a["at"] == at.isoformat() and a.get("label") == label), None)
    if existing:
        alarm, note = existing, "（這個鬧鐘本來就設好了）"
        if replaced:
            save_alarms(alarms)
    else:
        alarm = {"id": uuid.uuid4().hex[:8], "at": at.isoformat(), "label": label,
                 "created_at": now().isoformat()}
        alarms.append(alarm)
        save_alarms(alarms)
        note = ""
    caption = caption_for(at)
    if after_midnight_tomorrow(at):
        caption = f"{at.month}月{at.day}日{period_word(at.hour)}"
        note += (f"（現在是凌晨，鬧鐘設在 {at.month}月{at.day}日；請跟使用者說出日期，"
                 f"如果他指的是今天 {now().month}月{now().day}日早上，可以請他再說一次）")
    if replaced:
        old = datetime.fromisoformat(replaced["at"])
        note += f"（已取代原本 {old:%H:%M} 的鬧鐘）"
    if alarm.get("label"):
        caption += f"・{alarm['label']}"
    return {
        "content": f"已設定鬧鐘：{describe(alarm)}{note}",
        "card": {"kind": "quick_done", "title": "鬧鐘已改好" if replaced else "鬧鐘已設定", "value": f"{at:%H:%M}",
                 "caption": caption, "icon": "alarm"},
    }


def alarm_list(_params: dict) -> dict:
    current = now()
    upcoming = [a for a in load_alarms() if datetime.fromisoformat(a["at"]) > current]
    upcoming.sort(key=lambda a: a["at"])
    if not upcoming:
        return {"content": "目前沒有設定任何鬧鐘。",
                "card": {"kind": "info", "title": "鬧鐘", "body": "目前沒有設定任何鬧鐘。"}}
    items = []
    for a in upcoming:
        at = datetime.fromisoformat(a["at"])
        items.append({"label": f"{caption_for(at)} {at:%H:%M}", "value": a.get("label") or "鬧鐘"})
    lines = "\n".join(f"- {describe(a)}" for a in upcoming)
    return {
        "content": f"共有 {len(upcoming)} 個鬧鐘：\n{lines}",
        "card": {"kind": "info", "title": "鬧鐘", "body": f"共有 {len(upcoming)} 個鬧鐘", "items": items},
    }


def _spoken(alarm: dict) -> str:
    at = datetime.fromisoformat(alarm["at"])
    return f"{caption_for(at)} {at:%H:%M}"


def _day_filter(hits: list[dict], day, current: datetime) -> list[dict]:
    if not (isinstance(day, str) and day):
        return hits
    today = current.date()
    want = {"today": today, "tomorrow": today + timedelta(days=1),
            "day_after_tomorrow": today + timedelta(days=2)}.get(day)
    if want is None and IN_DAYS_RE.match(day):
        want = today + timedelta(days=int(IN_DAYS_RE.match(day).group(1)))
    if want is None and DATE_RE.match(day):
        want = date.fromisoformat(day)
    return [a for a in hits if datetime.fromisoformat(a["at"]).date() == want]


def find_cancel_targets(alarms: list[dict], params: dict) -> list[dict]:
    """all_matching=true：取消符合時間／日期的全部（「明天那些不要了」「兩個都刪」）。"""
    current = now()
    hits = sorted((a for a in alarms if datetime.fromisoformat(a["at"]) > current), key=lambda a: a["at"])
    time_str = params.get("time")
    if isinstance(time_str, str) and time_str.strip():
        m = TIME_RE.match(time_str.strip())
        if not m:
            raise ToolError("請說出要取消的鬧鐘時間，例如早上六點半")
        hhmm = f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
        hits = [a for a in hits if datetime.fromisoformat(a["at"]).strftime("%H:%M") == hhmm]
    label = params.get("label")
    label = label.strip() if isinstance(label, str) else ""
    if label:
        hits = [a for a in hits if label in (a.get("label") or "")]
    if not (params.get("time") or params.get("day") or label):
        raise ToolError("要一次取消好幾個時，請說出名稱、哪一天或幾點的；全部刪掉請用 alarm_cancel_all")
    before_day = hits
    hits = _day_filter(hits, params.get("day"), current)
    if not hits:
        if before_day:
            # 「今天設的開會」常被填成 day=today，其實鬧鐘在明天：說出有哪些，不要讓人以為不存在
            names = "、".join(_spoken(a) + (f"：{a['label']}" if a.get("label") else "") for a in before_day[:5])
            raise ToolError(f"那一天沒有符合的鬧鐘，但其他天有：{names}。日期是指鬧鐘響的那天；要刪這些的話再說一次")
        raise ToolError("沒有符合的鬧鐘")
    return hits


def find_cancel_target(alarms: list[dict], params: dict) -> dict:
    """依 id、時間（可加日期）或「最近設定的那個」找出要取消的鬧鐘。錯誤訊息會直接給使用者看，所以不提 id。"""
    current = now()
    upcoming = sorted((a for a in alarms if datetime.fromisoformat(a["at"]) > current), key=lambda a: a["at"])
    alarm_id = params.get("id")
    if isinstance(alarm_id, str) and alarm_id.strip():
        target = next((a for a in alarms if a["id"] == alarm_id.strip()), None)
        if target is None:
            raise ToolError("找不到這個鬧鐘，它可能已經取消了")
        return target
    time_str = params.get("time")
    label = params.get("label")
    if isinstance(label, str) and label.strip() and not (isinstance(time_str, str) and time_str.strip()):
        # 只說名稱（「刪掉泡牛奶的鬧鐘」）：用名稱找；已經響過的要講清楚，不要列出一堆無關的
        name = label.strip()
        named = _day_filter([a for a in upcoming if name in (a.get("label") or "")], params.get("day"), current)
        if len(named) == 1:
            return named[0]
        if not named:
            past = [a for a in alarms if name in (a.get("label") or "")]
            if past:
                raise ToolError(f"「{name}」的鬧鐘（{datetime.fromisoformat(past[-1]['at']):%H:%M}）時間已經過了，不用再刪")
            raise ToolError(f"沒有叫「{name}」的鬧鐘")
        names = "、".join(_spoken(a) for a in named)
        raise ToolError(f"有 {len(named)} 個「{name}」的鬧鐘：{names}，要取消哪一個？")
    if isinstance(time_str, str) and time_str.strip():
        m = TIME_RE.match(time_str.strip())
        if not m:
            raise ToolError("請說出要取消的鬧鐘時間，例如早上六點半")
        hhmm = f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
        hits = [a for a in upcoming if datetime.fromisoformat(a["at"]).strftime("%H:%M") == hhmm]
        label = params.get("label")
        if isinstance(label, str) and label.strip() and len(hits) > 1:
            named = [a for a in hits if label.strip() in (a.get("label") or "")]
            hits = named or hits
        hits = _day_filter(hits, params.get("day"), current)
        if not hits:
            raise ToolError(f"沒有 {hhmm} 的鬧鐘")
        if len(hits) > 1:
            names = "、".join(_spoken(a) + (f"（{a['label']}）" if a.get("label") else "") for a in hits)
            same_day = len({datetime.fromisoformat(a["at"]).date() for a in hits}) == 1
            # 同一天同時間的好幾個，問「哪一天」沒有用：請使用者選名稱，或一起刪（all_matching）
            ask = "要刪哪一個？也可以全部一起刪" if same_day else "請說是哪一天的"
            raise ToolError(f"有 {len(hits)} 個 {hhmm} 的鬧鐘：{names}，{ask}")
        return hits[0]
    if params.get("latest"):
        if not upcoming:
            raise ToolError("目前沒有設定任何鬧鐘")
        return max(upcoming, key=lambda a: a.get("created_at") or "")
    if len(upcoming) == 1:
        return upcoming[0]
    if not upcoming:
        raise ToolError("目前沒有設定任何鬧鐘")
    raise ToolError("要取消哪一個鬧鐘呢？目前有：" + "、".join(_spoken(a) for a in upcoming))


def alarm_cancel(params: dict) -> dict:
    alarms = load_alarms()
    targets = [find_cancel_target(alarms, params)]
    return _cancel(alarms, targets)


def alarm_cancel_matching(params: dict) -> dict:
    """一次取消好幾個（工具設定 confirm，使用者已在確認卡同意）。"""
    alarms = load_alarms()
    return _cancel(alarms, find_cancel_targets(alarms, params))


def _cancel(alarms: list[dict], targets: list[dict]) -> dict:
    for t in targets:
        alarms.remove(t)
    save_alarms(alarms)
    if len(targets) > 1:
        names = "、".join(describe(t) for t in targets)
        return {
            "content": f"已取消 {len(targets)} 個鬧鐘：{names}",
            "card": {"kind": "quick_done", "title": "鬧鐘已取消", "value": f"{len(targets)} 個",
                     # 寫出名稱，看得出刪的是哪幾個
                     "caption": "、".join(datetime.fromisoformat(t["at"]).strftime("%H:%M")
                                         + (f" {t['label']}" if t.get("label") else "") for t in targets),
                     "icon": "check"},
        }
    target = targets[0]
    at = datetime.fromisoformat(target["at"])
    # 卡片寫出是哪一個（含名稱），使用者才看得出有沒有取消錯
    caption = caption_for(at) + (f"・{target['label']}" if target.get("label") else "")
    return {
        "content": f"已取消鬧鐘：{describe(target)}",
        "card": {"kind": "quick_done", "title": "鬧鐘已取消", "value": f"{at:%H:%M}",
                 "caption": caption, "icon": "check"},
    }


def alarm_cancel_all(_params: dict) -> dict:
    """刪掉全部鬧鐘（工具設定 confirm，執行前已由使用者在確認卡同意）。"""
    alarms = load_alarms()
    if not alarms:
        raise ToolError("目前沒有任何鬧鐘")
    names = "、".join(describe(a) for a in sorted(alarms, key=lambda a: a["at"]))
    save_alarms([])
    return {
        "content": f"已刪掉全部 {len(alarms)} 個鬧鐘：{names}",
        "card": {"kind": "quick_done", "title": "鬧鐘已全部刪除", "value": f"{len(alarms)} 個",
                 "caption": "已清空", "icon": "check"},
    }


COMMANDS = {"set": alarm_set, "list": alarm_list, "cancel": alarm_cancel, "cancel_all": alarm_cancel_all,
            "cancel_matching": alarm_cancel_matching}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        command = sys.argv[1] if len(sys.argv) > 1 else ""
        if command not in COMMANDS:
            raise ToolError(f"未知的子指令「{command}」（應為 set / list / cancel / cancel_all / cancel_matching）")
        emit({"type": "result", "ok": True, **COMMANDS[command](read_params())})
    except ToolError as e:
        emit({"type": "result", "ok": False, "error": str(e), "retryable": e.retryable})
    except Exception as e:
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"鬧鐘工具內部錯誤：{e}", "retryable": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
