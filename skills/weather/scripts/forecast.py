#!/usr/bin/env python3
"""weather_forecast：以 Open-Meteo 查詢今天／明天的天氣，回傳 weather 卡。

協定見 skills/SPEC.md §4。只用標準函式庫。
- JOBS_WEATHER_MOCK=1        改用 scripts/fixtures/ 的假資料，不連網
- JOBS_WEATHER_MOCK=offline  模擬網路失敗
- JOBS_WEATHER_GEOCODE_URL / JOBS_WEATHER_FORECAST_URL  覆蓋 API 位址
"""
from __future__ import annotations

import json
import os
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request

GEOCODE_URL = os.environ.get("JOBS_WEATHER_GEOCODE_URL") or "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = os.environ.get("JOBS_WEATHER_FORECAST_URL") or "https://api.open-meteo.com/v1/forecast"
HTTP_TIMEOUT_S = 6
USER_AGENT = "SsunJOBS-weather-skill/0.1"
FIXTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

# 內建座標：台灣縣市與常見地點，不必先查地名
CITIES: dict[str, tuple[float, float]] = {
    "台北": (25.0330, 121.5654), "新北": (25.0120, 121.4657), "桃園": (24.9936, 121.3010),
    "台中": (24.1477, 120.6736), "台南": (22.9999, 120.2270), "高雄": (22.6273, 120.3014),
    "基隆": (25.1276, 121.7392), "新竹": (24.8138, 120.9675), "苗栗": (24.5602, 120.8214),
    "彰化": (24.0518, 120.5161), "南投": (23.9609, 120.9719), "雲林": (23.7092, 120.4313),
    "嘉義": (23.4801, 120.4491), "屏東": (22.5519, 120.5487), "宜蘭": (24.7021, 121.7378),
    "花蓮": (23.9871, 121.6015), "台東": (22.7583, 121.1444), "澎湖": (23.5711, 119.5793),
    "金門": (24.4493, 118.3767), "馬祖": (26.1608, 119.9497), "墾丁": (21.9450, 120.7987),
    "日月潭": (23.8577, 120.9157), "阿里山": (23.5100, 120.8029), "淡水": (25.1696, 121.4410),
}

# WMO 天氣代碼 → (繁中描述, 語意圖示名)
WMO_CODES: dict[int, tuple[str, str]] = {
    0: ("晴天", "sunny"), 1: ("晴朗", "sunny"), 2: ("晴時多雲", "partly_cloudy"), 3: ("陰天", "cloudy"),
    45: ("有霧", "fog"), 48: ("霧淞", "fog"),
    51: ("毛毛雨", "drizzle"), 53: ("毛毛雨", "drizzle"), 55: ("毛毛雨", "drizzle"),
    56: ("凍毛毛雨", "drizzle"), 57: ("凍毛毛雨", "drizzle"),
    61: ("小雨", "rain"), 63: ("有雨", "rain"), 65: ("大雨", "heavy_rain"),
    66: ("凍雨", "rain"), 67: ("凍雨", "heavy_rain"),
    71: ("小雪", "snow"), 73: ("下雪", "snow"), 75: ("大雪", "snow"), 77: ("霰", "snow"),
    80: ("陣雨", "rain"), 81: ("陣雨", "rain"), 82: ("強陣雨", "heavy_rain"),
    85: ("陣雪", "snow"), 86: ("大陣雪", "snow"),
    95: ("雷雨", "thunderstorm"), 96: ("雷雨夾冰雹", "thunderstorm"), 99: ("強雷雨夾冰雹", "thunderstorm"),
}
DAYS = {
    "today": (0, "今天", "今日天氣"),
    "tomorrow": (1, "明天", "明日天氣"),
    "day_after_tomorrow": (2, "後天", "後天天氣"),
}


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


def describe(code) -> tuple[str, str]:
    try:
        return WMO_CODES[int(code)]
    except (TypeError, ValueError, KeyError):
        return ("多雲", "cloudy")


def normalize_city(city: str) -> str:
    city = city.strip().replace("臺", "台")
    for suffix in ("市", "縣"):
        if city.endswith(suffix) and city[: -len(suffix)] in CITIES:
            return city[: -len(suffix)]
    return city


def _load_fixture(name: str) -> dict:
    with open(os.path.join(FIXTURE_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def get_json(kind: str, url: str, params: dict) -> dict:
    mock = os.environ.get("JOBS_WEATHER_MOCK", "").strip().lower()
    if mock in ("offline", "fail"):
        raise ToolError("無法連線到氣象服務（模擬離線）", retryable=True)
    if mock in ("1", "true", "yes"):
        if kind == "geocode":
            return _load_fixture("geocode.json").get(params["name"], {"generationtime_ms": 0.1})
        return _load_fixture("forecast.json")

    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ToolError(f"氣象服務回應錯誤（HTTP {e.code}）", retryable=e.code >= 500 or e.code == 429) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ToolError("無法連線到氣象服務，可能沒有網路", retryable=True) from e
    except json.JSONDecodeError as e:
        raise ToolError("氣象服務回傳的資料無法解析", retryable=True) from e


def locate(city: str) -> tuple[str, float, float]:
    name = normalize_city(city)
    if name in CITIES:
        lat, lon = CITIES[name]
        return name, lat, lon
    data = get_json("geocode", GEOCODE_URL, {"name": name, "count": 1, "language": "zh", "format": "json"})
    hits = data.get("results") or []
    if not hits:
        raise ToolError(f"找不到「{city}」這個地方，請換個說法或加上縣市")
    hit = hits[0]
    label = hit.get("name") or name
    # 國外地點加上國家，讓使用者知道查到的是哪裡（例如「亞特蘭提斯」會對到南非的 Atlantis）
    country = hit.get("country") or hit.get("country_code")
    if hit.get("country_code") not in (None, "TW") and country:
        label = f"{label}（{country}）"
    return label, float(hit["latitude"]), float(hit["longitude"])


def fetch_forecast(lat: float, lon: float) -> dict:
    data = get_json("forecast", FORECAST_URL, {
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3, "wind_speed_unit": "kmh",
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "wind_speed_10m_max,relative_humidity_2m_mean",
    })
    if not isinstance(data.get("daily"), dict):
        raise ToolError("氣象服務回傳的資料不完整", retryable=True)
    return data


def make_summary(word: str, rain: int | None, hi: float, lo: float) -> str:
    if rain is not None and rain >= 70:
        return f"{word}很可能會下雨，出門記得帶傘。"
    if rain is not None and rain >= 40:
        return f"{word}可能會下雨，建議帶把傘。"
    if hi >= 33:
        return f"{word}天氣炎熱，注意防曬、多喝水。"
    if lo <= 14:
        return f"{word}天氣偏冷，記得加件外套。"
    return f"{word}天氣不錯，適合外出。"


def run(params: dict) -> dict:
    city = params.get("city")
    if not isinstance(city, str) or not city.strip():
        # 沒說城市：用家裡的所在地（JOBS_WEATHER_CITY，由安裝的人設定）
        city = os.environ.get("JOBS_WEATHER_CITY", "").strip()
        if not city:
            raise ToolError("想查哪個城市的天氣呢？")
    day = params.get("day") or "today"
    if day not in DAYS:
        raise ToolError("目前只能查今天、明天和後天的天氣")
    index, word, day_label = DAYS[day]

    name, lat, lon = locate(city)
    data = fetch_forecast(lat, lon)
    daily = data["daily"]
    current = data.get("current") or {}

    def pick(field: str):
        values = daily.get(field) or []
        return values[index] if index < len(values) else None

    if pick("temperature_2m_max") is None:
        raise ToolError(f"沒有{word}的預報資料", retryable=True)
    hi, lo = float(pick("temperature_2m_max")), float(pick("temperature_2m_min") or pick("temperature_2m_max"))
    rain = pick("precipitation_probability_max")
    rain = None if rain is None else int(round(rain))
    if index == 0 and current:
        temp = current.get("temperature_2m", hi)
        condition, icon = describe(current.get("weather_code", pick("weather_code")))
        wind = current.get("wind_speed_10m", pick("wind_speed_10m_max"))
        humidity = current.get("relative_humidity_2m", pick("relative_humidity_2m_mean"))
    else:
        temp = hi
        condition, icon = describe(pick("weather_code"))
        wind = pick("wind_speed_10m_max")
        humidity = pick("relative_humidity_2m_mean")

    # 口語摘要帶地點與氣溫：多件事一起回答時只唸摘要，要能回答「會不會冷」「哪裡比較熱」
    advice = make_summary(word, rain, hi, lo).removeprefix(word)
    summary = f"{name}{word} {round(lo)} 到 {round(hi)} 度，{advice}"
    card = {
        "kind": "weather",
        "location": name,
        "day_label": day_label,
        "temp_c": int(round(float(temp))),
        "condition": condition,
        "icon": icon,
        "summary": summary,
    }
    if rain is not None:
        card["rain_pct"] = rain
    if wind is not None:
        card["wind_kmh"] = int(round(float(wind)))
    if humidity is not None:
        card["humidity_pct"] = int(round(float(humidity)))

    facts = [f"{name}{word}{condition}", f"最高 {round(hi)} 度、最低 {round(lo)} 度"]
    if index == 0 and current:
        facts.append(f"目前 {card['temp_c']} 度")
    if rain is not None:
        facts.append(f"降雨機率 {rain}%")
    if "wind_kmh" in card:
        facts.append(f"風速每小時 {card['wind_kmh']} 公里")
    if "humidity_pct" in card:
        facts.append(f"濕度 {card['humidity_pct']}%")
    return {"content": "，".join(facts) + "。" + word + advice, "card": card}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        emit({"type": "result", "ok": True, **run(read_params())})
    except ToolError as e:
        emit({"type": "result", "ok": False, "error": str(e), "retryable": e.retryable})
    except Exception as e:
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"天氣工具內部錯誤：{e}", "retryable": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
