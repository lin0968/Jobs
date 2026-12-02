"""天氣：Open-Meteo（免費、不需金鑰）。台灣縣市與常見景點的座標內建，不必先上網查地名；
其他地方才用 Open-Meteo 的地名查詢。送出去的只有地名或座標。查不到時丟出 WeatherError，由畫面如實說明。"""
import json
import time
import urllib.parse
import urllib.request

from ..net import urlopen

FORECAST = "https://api.open-meteo.com/v1/forecast"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
TIMEOUT = 6

CITIES = {
    "台北": (25.0330, 121.5654), "新北": (25.0120, 121.4657), "桃園": (24.9936, 121.3010), "台中": (24.1477, 120.6736),
    "台南": (22.9999, 120.2270), "高雄": (22.6273, 120.3014), "基隆": (25.1276, 121.7392), "新竹": (24.8138, 120.9675),
    "苗栗": (24.5602, 120.8214), "彰化": (24.0518, 120.5161), "南投": (23.9609, 120.9719), "雲林": (23.7092, 120.4313),
    "嘉義": (23.4801, 120.4491), "屏東": (22.5519, 120.5487), "宜蘭": (24.7021, 121.7378), "花蓮": (23.9871, 121.6015),
    "台東": (22.7583, 121.1444), "澎湖": (23.5711, 119.5793), "金門": (24.4493, 118.3767), "馬祖": (26.1608, 119.9497),
    "連江": (26.1608, 119.9497), "墾丁": (21.9450, 120.7987), "恆春": (22.0036, 120.7445), "日月潭": (23.8577, 120.9157),
    "阿里山": (23.5100, 120.8029), "合歡山": (24.1384, 121.2716), "淡水": (25.1696, 121.4410), "九份": (25.1097, 121.8443),
    "綠島": (22.6614, 121.4900), "蘭嶼": (22.0447, 121.5486), "小琉球": (22.3389, 120.3700),
}
DAYS = {"今天": 0, "明天": 1, "後天": 2, "大後天": 3}

# WMO 天氣代碼 → (中文, 圖示)
CODES = [((0,), "晴天", "sun"), ((1,), "晴朗", "sun"), ((2,), "晴時多雲", "partly"), ((3,), "陰天", "cloud"),
         ((45, 48), "有霧", "fog"), ((51, 53, 55, 56, 57), "毛毛雨", "rain"), ((61, 63, 66, 80, 81), "有雨", "rain"),
         ((65, 67, 82), "大雨", "rain"), ((71, 73, 75, 77, 85, 86), "下雪", "snow"), ((95, 96, 99), "雷雨", "storm")]


class WeatherError(Exception):
    pass


def describe_code(code) -> tuple[str, str]:
    for codes, text, icon in CODES:
        if code in codes:
            return text, icon
    return "多雲", "cloud"


def normalize(place: str) -> str:
    place = (place or "").replace("臺", "台").strip()
    for suffix in ("市", "縣"):
        if place.endswith(suffix) and place[:-1] in CITIES:
            return place[:-1]
    return place


def find_city(text: str) -> str | None:
    """在一句話裡找內建的地名（例如「明天高雄天氣如何」→ 高雄）。"""
    text = text.replace("臺", "台")
    hits = [c for c in CITIES if c in text]
    return max(hits, key=len) if hits else None


def _get(url: str, params: dict) -> dict:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "LocalChat"})
    try:
        with urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise WeatherError("目前查不到天氣資料，可能沒有網路") from e


def locate(place: str) -> tuple[str, float, float]:
    place = normalize(place)
    if place in CITIES:
        lat, lon = CITIES[place]
        return place, lat, lon
    data = _get(GEOCODE, {"name": place, "count": 1, "language": "zh", "format": "json"})
    hit = (data.get("results") or [None])[0]
    if not hit:
        raise WeatherError(f"找不到「{place}」這個地方")
    return place, hit["latitude"], hit["longitude"]


_cache: dict = {}


def forecast(lat: float, lon: float) -> dict:
    key = (round(lat, 2), round(lon, 2))
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < 600:          # 10 分鐘內不重複查
        return hit[1]
    data = _get(FORECAST, {
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 4, "wind_speed_unit": "kmh",
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "wind_speed_10m_max,relative_humidity_2m_mean"})
    if "daily" not in data:
        raise WeatherError("天氣資料不完整")
    _cache[key] = (time.monotonic(), data)
    return data


def report(place: str, day: int = 0) -> dict:
    """查天氣，回傳畫面卡片（UI-06）、要唸的完整句子、一句總結。"""
    name, lat, lon = locate(place)
    data = forecast(lat, lon)
    daily, cur = data["daily"], data.get("current") or {}
    day = max(0, min(day, len(daily["time"]) - 1))

    def pick(field, default=0):
        values = daily.get(field) or []
        v = values[day] if day < len(values) else None
        return default if v is None else v

    hi, lo = round(pick("temperature_2m_max")), round(pick("temperature_2m_min"))
    rain = int(pick("precipitation_probability_max"))
    if day == 0 and cur:
        temp = round(cur.get("temperature_2m", hi))
        cond, icon = describe_code(cur.get("weather_code", pick("weather_code")))
        wind = round(cur.get("wind_speed_10m", pick("wind_speed_10m_max")))
        humidity = round(cur.get("relative_humidity_2m", pick("relative_humidity_2m_mean")))
    else:
        temp = hi
        cond, icon = describe_code(pick("weather_code"))
        wind = round(pick("wind_speed_10m_max"))
        humidity = round(pick("relative_humidity_2m_mean"))
    label = [k for k, v in DAYS.items() if v == day][0] if day in DAYS.values() else f"{day} 天後"
    if rain >= 70:
        summary = f"{label}很可能會下雨，出門記得帶傘。"
    elif rain >= 40:
        summary = f"{label}可能會下雨，建議帶把傘。"
    elif hi >= 33:
        summary = f"{label}天氣炎熱，注意防曬、多喝水。"
    elif lo <= 14:
        summary = f"{label}天氣偏冷，記得加件外套。"
    else:
        summary = f"{label}天氣不錯，適合外出。"
    spoken = f"{name}{label}{cond}，最高 {hi} 度、最低 {lo} 度，降雨機率百分之 {rain}。{summary}"
    title = "今日天氣" if day == 0 else f"{label}天氣" if label.endswith("天") else f"{label}天氣"
    card = {"place": f"{name}・{'明日' if day == 1 else '今日' if day == 0 else label}天氣", "temp": temp, "cond": cond,
            "icon": icon, "rain": rain, "wind": wind, "humidity": humidity}
    return {"card": card, "spoken": spoken, "summary": summary, "title": title,
            "facts": f"{name}{label}：{cond}，最高{hi}度、最低{lo}度，降雨機率{rain}%，風速{wind}公里，濕度{humidity}%"}


def now_brief(place: str) -> dict:
    """待機畫面的天氣小卡：目前溫度與天氣。"""
    name, lat, lon = locate(place)
    cur = forecast(lat, lon).get("current") or {}
    text, icon = describe_code(cur.get("weather_code"))
    return {"temp": round(cur.get("temperature_2m", 0)), "text": text, "icon": icon, "city": name}
