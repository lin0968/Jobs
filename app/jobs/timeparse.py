"""中文時間解析（鬧鐘、提醒用）。4B 模型算日期時間容易錯，這種固定句型交給規則處理。

  parse("明天早上七點叫我起床")      → 明天 07:00
  parse("下午三點十五分提醒我開會")  → 今天 15:15（已過就是明天）
  parse("十分鐘後提醒我關火")        → 現在＋10 分鐘
  parse("八點")                      → 接下來最近的 08:00 或 20:00
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9}
NUM = r"[0-9０-９零〇一二兩两三四五六七八九十]+"


def number(text: str) -> int | None:
    """「二十三」「十五」「7」「１２」→ 整數；看不懂回傳 None。"""
    text = text.translate(str.maketrans("０１２３４５６７８９", "0123456789")).strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if "十" in text:
        tens, _, ones = text.partition("十")
        t = _DIGITS.get(tens, None) if tens else 1
        o = _DIGITS.get(ones, None) if ones else 0
        return None if t is None or o is None else t * 10 + o
    value = 0
    for ch in text:
        if ch not in _DIGITS:
            return None
        value = value * 10 + _DIGITS[ch]
    return value


@dataclass
class When:
    at: datetime
    relative: bool = False          # 「十分鐘後」這種

    def describe(self, now: datetime | None = None) -> str:
        return describe(self.at, now)


WEEK = "一二三四五六日"


def day_word(at: datetime, now: datetime) -> str:
    days = (at.date() - now.date()).days
    return {0: "今天", 1: "明天", 2: "後天"}.get(days) or f"{at.month}月{at.day}日（星期{WEEK[at.weekday()]}）"


def period_word(hour: int) -> str:
    if hour < 5:
        return "凌晨"
    if hour < 11:
        return "早上"
    if hour < 13:
        return "中午"
    if hour < 18:
        return "下午"
    return "晚上"


def describe(at: datetime, now: datetime | None = None) -> str:
    """給人看的說法：「明天早上 07:00」。"""
    now = now or datetime.now()
    return f"{day_word(at, now)}{period_word(at.hour)} {at:%H:%M}"


_CN = "零一二三四五六七八九"


def cn(n: int) -> str:
    """0～99 → 國字（朗讀用）。"""
    if n < 10:
        return _CN[n]
    if n < 20:
        return "十" + (_CN[n % 10] if n % 10 else "")
    return _CN[n // 10] + "十" + (_CN[n % 10] if n % 10 else "")


def spoken(at: datetime, now: datetime | None = None, relative: bool = False) -> str:
    """給朗讀用的說法：「明天早上七點」「今天下午三點十五分」「十分鐘後」。"""
    now = now or datetime.now()
    if relative:
        minutes = max(1, round((at - now).total_seconds() / 60))
        if minutes < 60:
            return f"{cn(minutes)}分鐘後"
        h, m = divmod(minutes, 60)
        return f"{'兩' if h == 2 else cn(h)}個小時{f'又{cn(m)}分鐘' if m else ''}後"
    hour = at.hour % 12 or 12
    h = "兩" if hour == 2 else cn(hour)
    m = at.minute
    tail = "點" if m == 0 else "點半" if m == 30 else f"點零{_CN[m]}分" if m < 10 else f"點{cn(m)}分"
    return f"{day_word(at, now)}{period_word(at.hour)}{h}{tail}"


_RELATIVE = re.compile(
    rf"(?:(?P<h>{NUM}|半)\s*個?\s*(?P<half>半)?\s*(?:小時|鐘頭))?\s*(?:(?P<m>{NUM})\s*分(?:鐘)?)?\s*(?:之後|以後|後)")
_CLOCK = re.compile(r"(?P<h>\d{1,2})\s*[:：]\s*(?P<m>\d{2})")
_HOUR = re.compile(rf"(?P<h>{NUM})\s*(?:點鐘|點|時)(?:\s*(?P<half>半)|\s*(?P<q>一刻|三刻)|\s*(?P<m>{NUM})\s*分?)?")
_WEEKDAY = re.compile(r"(?P<next>下個?)?(?:星期|禮拜|週|周)(?P<d>[一二三四五六日天1-7])")
_PERIODS = [("凌晨", "early"), ("清晨", "morning"), ("早上", "morning"), ("上午", "morning"), ("早晨", "morning"),
            ("中午", "noon"), ("下午", "afternoon"), ("傍晚", "evening"), ("晚上", "evening"), ("今晚", "evening"),
            ("明晚", "evening"), ("夜裡", "night"), ("半夜", "night"), ("明早", "morning"), ("今早", "morning")]


def parse(text: str, now: datetime | None = None, prefer_future: bool = True, morning: bool = False) -> When | None:
    """從一句話裡找出時間。找不到回傳 None。

    morning：沒說上下午時偏向早上（「明天六點半把我叫起來」是早上，不是傍晚）。
    """
    now = (now or datetime.now()).replace(second=0, microsecond=0)
    text = text.replace(" ", "")

    # 1. 相對時間：「十分鐘後」「半小時後」「一個半小時後」「兩小時三十分後」
    m = _RELATIVE.search(text)
    if m and (m.group("h") or m.group("m")):
        hours = 0.5 if m.group("h") == "半" else (number(m.group("h")) or 0) if m.group("h") else 0
        if m.group("half"):
            hours += 0.5
        minutes = number(m.group("m")) if m.group("m") else 0
        if minutes is not None and (hours or minutes):
            return When(now + timedelta(hours=hours, minutes=minutes), relative=True)

    # 2. 哪一天
    day = None
    if "大後天" in text:
        day = 3
    elif "後天" in text:
        day = 2
    elif any(w in text for w in ("明天", "明日", "明早", "明晚")):
        day = 1
    elif any(w in text for w in ("今天", "今日", "今晚", "今早")):
        day = 0
    weekday = _WEEKDAY.search(text)
    if weekday:
        d = weekday.group("d")
        target = 6 if d in "日天7" else ("一二三四五六".index(d) if d in "一二三四五六" else int(d) - 1)
        if weekday.group("next"):           # 下週X：下一個日曆週的那一天
            day = (7 - now.weekday()) + target
        else:                               # 週X：這週或接下來最近的那一天
            day = (target - now.weekday()) % 7

    # 3. 時段
    period = next((p for word, p in _PERIODS if word in text), None)

    # 4. 幾點幾分
    hour = minute = None
    m = _CLOCK.search(text)
    if m:
        hour, minute = int(m.group("h")), int(m.group("m"))
    else:
        m = _HOUR.search(text)
        if m:
            hour = number(m.group("h"))
            minute = 30 if m.group("half") else 15 if m.group("q") == "一刻" else 45 if m.group("q") == "三刻" \
                else (number(m.group("m")) if m.group("m") else 0)
    if hour is None or minute is None or hour > 24 or minute > 59:
        return None

    # 5. 依時段換成 24 小時制
    explicit_pm = False
    if period in ("evening", "night") and hour == 12:     # 晚上／半夜十二點＝當天午夜
        hour = 24
    elif period in ("afternoon", "evening") and hour < 12:
        hour += 12
        explicit_pm = True
    elif period == "noon" and hour < 11:
        hour += 12
    elif period == "night" and hour < 5:
        pass
    elif period == "night" and hour >= 9 and hour < 12:
        hour += 12
    elif period in ("early", "morning") and hour == 12:
        hour = 0 if period == "early" else 12
    if hour == 24:
        hour = 0
        day = (day or 0) + 1

    base = now.replace(hour=0, minute=0)
    if day is not None:
        at = base + timedelta(days=day, hours=hour, minutes=minute)
        if period is None and hour <= 6 and not explicit_pm and not morning:     # 「明天三點」多半是下午三點
            at += timedelta(hours=12)
        return When(at)
    if period is not None:
        at = base + timedelta(hours=hour, minutes=minute)
        if prefer_future and at <= now:
            at += timedelta(days=1)
        return When(at)
    # 沒說哪天也沒說上下午：取接下來最近的一個（hour 或 hour+12）
    candidates = [base + timedelta(hours=h, minutes=minute) for h in {hour, (hour + 12) % 24 if hour < 12 else hour}]
    candidates += [c + timedelta(days=1) for c in candidates]
    future = sorted(c for c in candidates if c > now) if prefer_future else sorted(candidates)
    return When(future[0])
