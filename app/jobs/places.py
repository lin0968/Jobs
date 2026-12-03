"""附近的美食：用 OpenStreetMap 的店家資料找真實存在的餐廳、小吃、咖啡廳（免費、不需金鑰）。

- 找店：Nominatim 的類別搜尋（[amenity=restaurant] 等）與店名搜尋（「拉麵」），限定在位置周圍的方框內；
  Nominatim 連不上時改用 Overpass API（有好幾個鏡像站）。
- 地名 → 座標：台灣縣市用內建座標（weather.CITIES），其他地名（「台中車站」）用 Nominatim。
- 送出去的只有搜尋位置的座標或地名；User-Agent 只有程式名稱，不帶任何個人資料。
  Nominatim 規定每秒最多 1 次，這裡全程式（雲端版的所有帳號）共用一個節流。
- OSM 沒有評分：「好吃」用資料完整度（有寫料理種類、營業時間、網站）、Nominatim 的重要度（知名店家在前）
  與距離一起排序；問「宵夜」時優先列出現在還開著的店。
查不到時丟出 PlacesError（中文原因），由畫面如實說明。
"""
import json
import math
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

from ..net import urlopen
from .weather import CITIES, normalize

NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]
AGENT = "LocalChat/1.0"
TIMEOUT = 8
SHOW = 8                        # 畫面上最多列幾家
CACHE_SECONDS = 600
FOOD_AMENITY = ("restaurant", "fast_food", "cafe", "food_court", "ice_cream")
FOOD_SHOP = ("bakery", "pastry", "confectionery", "coffee", "tea", "beverages")


class PlacesError(Exception):
    pass


# ── 想吃的種類 ──────────────────────────────────────────────────
# 種類 → (店名關鍵字（Nominatim 店名搜尋，最多用前兩個）, OSM cuisine 值, 也要查的類別)
KINDS = {
    "牛肉麵": (["牛肉麵"], ["beef_noodle"], []),
    "拉麵": (["拉麵", "ラーメン"], ["ramen"], []),
    "滷肉飯": (["滷肉飯", "魯肉飯"], [], []),
    "水餃": (["水餃", "餃子"], ["dumpling", "dumplings"], []),
    "早午餐": (["早午餐", "brunch"], ["brunch"], []),
    "早餐": (["早餐", "豆漿"], ["breakfast"], []),
    "咖啡": (["咖啡", "cafe"], ["coffee_shop", "coffee"], ["cafe"]),
    "火鍋": (["火鍋", "涮涮鍋"], ["hot_pot", "hotpot", "shabu-shabu", "shabu_shabu"], []),
    "壽司": (["壽司"], ["sushi"], []),
    "燒肉": (["燒肉", "燒烤"], ["barbecue", "bbq", "yakiniku"], []),
    "牛排": (["牛排"], ["steak_house", "steak"], []),
    "披薩": (["披薩", "pizza"], ["pizza"], []),
    "漢堡": (["漢堡", "burger"], ["burger"], []),
    "炸雞": (["炸雞"], ["chicken", "fried_chicken"], []),
    "便當": (["便當"], ["bento", "lunch_box"], []),
    "海鮮": (["海鮮"], ["seafood"], []),
    "素食": (["素食", "蔬食"], ["vegetarian", "vegan"], []),
    "甜點": (["甜點", "甜品"], ["dessert", "cake", "waffle", "crepe", "ice_cream"], ["ice_cream"]),
    "麵包": (["麵包", "烘焙"], ["bakery"], []),
    "飲料": (["茶", "飲料"], ["bubble_tea", "tea", "juice"], []),
    "日式": (["日式", "日本料理"], ["japanese", "sushi", "ramen", "udon"], []),
    "韓式": (["韓式", "韓國"], ["korean"], []),
    "泰式": (["泰式", "泰國"], ["thai"], []),
    "義式": (["義大利", "義式"], ["italian", "pasta", "pizza"], []),
    "速食": ([], ["burger", "fried_chicken", "chicken"], ["fast_food"]),
}
ALIASES = {"咖啡廳": "咖啡", "咖啡店": "咖啡", "咖啡館": "咖啡", "早餐店": "早餐", "麵包店": "麵包", "手搖": "飲料",
           "飲料店": "飲料", "日本料理": "日式", "韓國料理": "韓式", "泰國菜": "泰式", "義大利麵": "義式", "蔬食": "素食",
           "鍋貼": "水餃", "餃子": "水餃", "魯肉飯": "滷肉飯", "pizza": "披薩", "甜品": "甜點", "燒烤": "燒肉",
           "涮涮鍋": "火鍋", "麻辣鍋": "火鍋", "brunch": "早午餐", "coffee": "咖啡", "ramen": "拉麵"}
NIGHT = ("宵夜", "消夜")
# 只表示「吃的」：不限定種類
GENERIC = re.compile(r"^(附近|周邊|這附近|好吃|好吃的|美食|餐廳|餐館|吃的|吃什麼|吃飯|吃東西|小吃|午餐|午飯|晚餐|晚飯|"
                     r"宵夜|消夜|料理|餐點|店|店家|的|東西|推薦|有什麼|找|\s)*$")

CUISINE_ZH = {
    "chinese": "中式", "taiwanese": "台式", "regional": "地方小吃", "local": "在地", "japanese": "日式", "korean": "韓式",
    "thai": "泰式", "vietnamese": "越式", "italian": "義式", "american": "美式", "french": "法式", "indian": "印度",
    "indonesian": "印尼", "malaysian": "馬來", "mexican": "墨西哥", "western": "西式", "international": "異國",
    "asian": "亞洲", "cantonese": "港式", "hong_kong": "港式", "sichuan": "川菜", "hakka": "客家",
    "pizza": "披薩", "burger": "漢堡", "ramen": "拉麵", "noodle": "麵食", "noodles": "麵食", "beef_noodle": "牛肉麵",
    "sushi": "壽司", "udon": "烏龍麵", "coffee_shop": "咖啡", "coffee": "咖啡", "tea": "茶飲", "bubble_tea": "手搖飲",
    "juice": "果汁", "breakfast": "早餐", "brunch": "早午餐", "hot_pot": "火鍋", "hotpot": "火鍋", "shabu-shabu": "涮涮鍋",
    "barbecue": "燒烤", "bbq": "燒烤", "yakiniku": "燒肉", "steak_house": "牛排", "steak": "牛排", "seafood": "海鮮",
    "vegetarian": "素食", "vegan": "純素", "dumpling": "水餃", "dumplings": "水餃", "chicken": "炸雞",
    "fried_chicken": "炸雞", "sandwich": "三明治", "dessert": "甜點", "cake": "蛋糕", "ice_cream": "冰品",
    "shaved_ice": "剉冰", "bakery": "麵包", "curry": "咖哩", "bento": "便當", "lunch_box": "便當", "rice": "飯食",
    "soup": "湯品", "fish": "魚料理", "kebab": "沙威瑪", "donut": "甜甜圈", "waffle": "鬆餅", "crepe": "可麗餅",
    "pasta": "義大利麵", "teahouse": "茶館", "bagel": "貝果", "fine_dining": "精緻料理", "buffet": "吃到飽",
}
AMENITY_ZH = {"restaurant": "餐廳", "fast_food": "小吃", "cafe": "咖啡廳", "food_court": "美食街", "ice_cream": "冰店",
              "bakery": "麵包店", "pastry": "糕餅店", "confectionery": "甜點店", "coffee": "咖啡", "tea": "茶飲",
              "beverages": "飲料店"}


def resolve(keyword: str) -> dict:
    """使用者說的種類 → 搜尋條件。{"label", "names", "cuisine", "extra", "night"}；label 空字串＝不限種類。"""
    text = (keyword or "").strip().lower()
    spec = {"label": "", "names": [], "cuisine": [], "extra": [], "night": any(w in text for w in NIGHT)}
    for word, key in sorted(ALIASES.items(), key=lambda kv: -len(kv[0])):
        if word in text:
            text = text.replace(word, key)
    for key, (names, cuisine, extra) in KINDS.items():
        if key in text:
            return {**spec, "label": key, "names": names, "cuisine": cuisine, "extra": extra}
    if text and not GENERIC.match(text) and len(text) <= 8:
        word = re.sub(r"(店|館|專賣店|餐廳)$", "", text) or text      # 「臭豆腐」「鹹酥雞」：用店名找
        return {**spec, "label": word, "names": [word]}
    return spec


# ── 營業時間（OSM opening_hours 常見寫法；看不懂就回傳 None） ─────────────
DAY_CODES = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
_DAYS = r"(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)(?:\s*-\s*(?:Mo|Tu|We|Th|Fr|Sa|Su))?"
_SPAN = r"\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}\+?"
RULE = re.compile(rf"(?:(?P<days>{_DAYS}(?:\s*,\s*{_DAYS})*)\s*:?\s+)?(?P<times>off|closed|{_SPAN}(?:\s*,\s*{_SPAN})*)", re.I)


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def schedule(hours: str) -> dict | None:
    """opening_hours → {星期幾(0=一): [(開始分鐘, 結束分鐘), ...]}；結束可以超過 24 小時（營業到隔天凌晨）。"""
    text = (hours or "").strip()
    if not text:
        return None
    if text == "24/7":
        return {d: [(0, 1440)] for d in range(7)}
    table = {}
    for rule in re.split(r"\s*;\s*", text):
        if not rule:
            continue
        m = RULE.fullmatch(rule)
        if not m:
            return None
        days = set()
        if m.group("days"):
            for part in re.split(r"\s*,\s*", m.group("days")):
                if part == "PH":
                    continue
                ends = [DAY_CODES.index(x.strip()) for x in part.split("-")]
                d = ends[0]
                while True:
                    days.add(d)
                    if d == ends[-1]:
                        break
                    d = (d + 1) % 7
            if not days:
                continue                    # 只寫國定假日的規則：略過
        else:
            days = set(range(7))
        spans = []
        if m.group("times").lower() not in ("off", "closed"):
            for span in re.split(r"\s*,\s*", m.group("times")):
                a, b = (s.strip().rstrip("+") for s in span.split("-"))
                start, end = _minutes(a), _minutes(b)
                if end <= start:
                    end += 1440             # 18:00-02:00：營業到隔天
                spans.append((start, end))
        for d in days:
            table[d] = spans                # 後面的規則蓋過前面的（OSM 的寫法）
    return table


def open_now(hours: str, now: datetime | None = None) -> bool | None:
    table = schedule(hours)
    if table is None:
        return None
    now = now or datetime.now()
    day, minute = now.weekday(), now.hour * 60 + now.minute
    if any(s <= minute < e for s, e in table.get(day, [])):
        return True
    if any(minute + 1440 < e for s, e in table.get((day - 1) % 7, [])):
        return True                          # 昨天開到今天凌晨
    return False if table else None


def today_hours(hours: str, now: datetime | None = None) -> str:
    table = schedule(hours)
    if not table:
        return ""
    now = now or datetime.now()
    spans = table.get(now.weekday())
    if spans is None:
        return ""
    if not spans:
        return "今天公休"
    if spans == [(0, 1440)]:
        return "24 小時"
    fmt = lambda m: f"{m // 60 % 24:02d}:{m % 60:02d}"
    return "、".join(f"{fmt(s)}–{fmt(e)}" for s, e in spans)


# ── 連線 ────────────────────────────────────────────────────────
_nominatim_lock = threading.Lock()
_nominatim_last = 0.0


def _get_json(req, timeout: float):
    with urlopen(req, timeout=timeout) as r:
        body = r.read()
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError as e:
        raise PlacesError("伺服器回傳的不是資料（可能正忙）") from e


def _nominatim(params: dict):
    """Nominatim 查詢：全程式每秒最多一次（使用規範）。"""
    global _nominatim_last
    query = {"format": "jsonv2", "accept-language": "zh-TW,zh", **params}
    req = urllib.request.Request(f"{NOMINATIM}?{urllib.parse.urlencode(query)}", headers={"User-Agent": AGENT})
    with _nominatim_lock:
        wait = 1.1 - (time.monotonic() - _nominatim_last)
        if wait > 0:
            time.sleep(wait)
        try:
            return _get_json(req, TIMEOUT)
        finally:
            _nominatim_last = time.monotonic()


def distance(lat1, lon1, lat2, lon2) -> float:
    """兩點距離（公尺）。"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(min(1.0, a)))


# ── 地名 → 座標 ─────────────────────────────────────────────────
_geo_cache: dict = {}


def geocode(place: str) -> tuple[str, float, float]:
    name = normalize(place)
    if name in CITIES:
        return name, *CITIES[name]
    key = name.replace("臺", "台")
    if key in _geo_cache:
        return _geo_cache[key]
    hit = None
    try:
        for extra in ({"countrycodes": "tw"}, {}):          # 先找台灣，找不到再找全世界
            found = _nominatim({"q": name, "limit": 1, **extra})
            if found:
                hit = found[0]
                break
    except Exception as e:
        raise PlacesError("目前查不到地點，可能沒有網路") from e
    if not hit:
        raise PlacesError(f"找不到「{place}」這個地方")
    result = (name, float(hit["lat"]), float(hit["lon"]))
    if len(_geo_cache) > 300:
        _geo_cache.clear()
    _geo_cache[key] = result
    return result


# ── 找店 ────────────────────────────────────────────────────────
def _box(lat, lon, radius):
    dlat = radius / 111320
    dlon = radius / (111320 * max(0.2, math.cos(math.radians(lat))))
    return f"{lon - dlon:.6f},{lat + dlat:.6f},{lon + dlon:.6f},{lat - dlat:.6f}"


def _address(addr: dict) -> str:
    """完整的門牌地址（Google 地圖用它找得到那家店）；沒有門牌號碼就回傳空字串。"""
    road, num = (addr or {}).get("road") or "", (addr or {}).get("house_number") or ""
    if not (road and num):
        return ""
    area = (addr.get("city") or addr.get("county") or addr.get("town") or "") + (addr.get("suburb") or addr.get("city_district") or "")
    return f"{area}{road}{num}{'' if num.endswith('號') else '號'}"


def _place(name, lat, lon, amenity, tags, address="", rank=None):
    if not name:
        return None
    branch = (tags.get("branch") or "").strip()
    if branch and branch not in name:
        name = f"{name} {branch}"
    return {"name": name.strip(), "lat": float(lat), "lon": float(lon), "amenity": amenity,
            "cuisine": [c.strip() for c in re.split(r"[;,]", tags.get("cuisine") or "") if c.strip()],
            "hours": (tags.get("opening_hours") or "").strip(), "website": bool(tags.get("website") or tags.get("contact:website")),
            "phone": bool(tags.get("phone") or tags.get("contact:phone")),
            "chain": bool(tags.get("brand") or tags.get("brand:wikidata")), "address": address, "rank": rank}


def _from_nominatim(item: dict, rank: int):
    cat, typ = item.get("category"), item.get("type")
    if not ((cat == "amenity" and typ in FOOD_AMENITY) or (cat == "shop" and typ in FOOD_SHOP)):
        return None                          # 店名搜尋會找到同名的大樓、路名：只留吃的
    tags = item.get("extratags") or {}
    tags = {**tags, **{k: v for k, v in (item.get("namedetails") or {}).items() if k == "branch"}}
    return _place(item.get("name"), item["lat"], item["lon"], typ, tags, _address(item.get("address") or {}), rank)


def _search_nominatim(lat, lon, spec, radius) -> list[dict]:
    if spec["label"]:
        # 最多查兩次（Nominatim 每秒一次，查越多越慢）：類別（咖啡廳）＋店名；不夠再從一般餐廳裡挑料理種類相符的
        queries = ([f"[amenity={a}]" for a in spec["extra"]] + spec["names"])[:2]
        if len(queries) < 2 and spec["cuisine"]:
            queries.append("[amenity=restaurant]")
    else:
        queries = ["[amenity=restaurant]", "[amenity=fast_food]"]
    out = []
    for q in queries:
        data = _nominatim({"q": q, "viewbox": _box(lat, lon, radius), "bounded": 1, "limit": 40,
                           "extratags": 1, "namedetails": 1, "addressdetails": 1})
        for i, item in enumerate(data if isinstance(data, list) else []):
            p = _from_nominatim(item, i)
            if p is None:
                continue
            if q == "[amenity=restaurant]" and spec["label"] and not _matches(p, spec):
                continue
            out.append(p)
    return out


def _matches(p, spec) -> bool:
    name = p["name"].lower()
    return any(c in spec["cuisine"] for c in p["cuisine"]) or any(n.lower() in name for n in spec["names"])


def _overpass_query(lat, lon, spec, radius) -> str:
    around = f"(around:{radius},{lat:.6f},{lon:.6f})"
    food = '["amenity"~"^(restaurant|fast_food|cafe|food_court|ice_cream)$"]'
    if spec["label"]:
        parts = []
        if spec["names"]:
            names = "|".join(re.escape(n) for n in spec["names"])
            parts.append(f'nwr{around}{food}["name"~"{names}",i];')
        if spec["cuisine"]:
            parts.append(f'nwr{around}{food}["name"]["cuisine"~"{"|".join(spec["cuisine"])}",i];')
        for a in spec["extra"]:
            parts.append(f'nwr{around}["amenity"="{a}"]["name"];')
        body = "".join(parts)
    else:
        body = f'nwr{around}["amenity"~"^(restaurant|fast_food)$"]["name"];'
    return f"[out:json][timeout:{TIMEOUT}];({body});out center tags 300;"


def _search_overpass(lat, lon, spec, radius) -> list[dict]:
    query = urllib.parse.urlencode({"data": _overpass_query(lat, lon, spec, radius)}).encode()
    last = None
    deadline = time.monotonic() + 2 * TIMEOUT
    for url in OVERPASS:
        left = deadline - time.monotonic()
        if left < 2:
            break
        try:
            req = urllib.request.Request(url, data=query, headers={"User-Agent": AGENT})
            data = _get_json(req, min(TIMEOUT, left))
        except Exception as e:                 # 這個鏡像站忙或壞了：換下一個
            last = e
            continue
        out = []
        for el in data.get("elements", []):
            tags = el.get("tags") or {}
            c = el.get("center") or el
            if "lat" not in c:
                continue
            name = tags.get("name:zh-Hant") or tags.get("name:zh_TW") or tags.get("name:zh") or tags.get("name")
            addr = ""
            if tags.get("addr:street") and tags.get("addr:housenumber"):
                addr = (tags.get("addr:city", "") + tags.get("addr:district", "") + tags["addr:street"]
                        + tags["addr:housenumber"] + ("" if tags["addr:housenumber"].endswith("號") else "號"))
            p = _place(name, c["lat"], c["lon"], tags.get("amenity", "restaurant"), tags, addr)
            if p:
                out.append(p)
        return out
    raise PlacesError("目前查不到附近的店家，可能沒有網路") from last


def _search(lat, lon, spec, radius) -> tuple[list[dict], str]:
    try:
        return _search_nominatim(lat, lon, spec, radius), "nominatim"
    except Exception as e:
        nominatim_error = e
    try:
        return _search_overpass(lat, lon, spec, radius), "overpass"
    except Exception:
        raise PlacesError("目前查不到附近的店家，可能沒有網路") from nominatim_error


def _rank(places, lat, lon, spec, now) -> list[dict]:
    seen, out = [], []
    for p in places:
        p["dist"] = distance(lat, lon, p["lat"], p["lon"])
        if any(q["name"] == p["name"] and distance(q["lat"], q["lon"], p["lat"], p["lon"]) < 60 for q in seen):
            continue                          # 同一家店（點和建築物各一筆）
        seen.append(p)
        quality = (bool(p["cuisine"]) + bool(p["hours"]) + 0.5 * p["website"] + 0.3 * p["phone"]
                   + (max(0.0, 1 - p["rank"] / 15) if p["rank"] is not None else 0))
        if p["chain"] and not spec["label"]:
            quality -= 0.8                    # 問「好吃的」時連鎖店往後排
        p["open"] = open_now(p["hours"], now) if p["hours"] else None
        score = p["dist"] / (1 + 0.3 * max(quality, -0.5))
        if p["open"] is False:
            score *= 3 if spec["night"] else 1.5
        elif p["open"] is True and spec["night"]:
            score *= 0.7
        p["score"] = score
        out.append(p)
    return sorted(out, key=lambda p: p["score"])


_cache: dict = {}


def nearby(lat: float, lon: float, keyword: str = "", now: datetime | None = None) -> dict:
    """座標附近的店家。回傳 {"items": [...], "radius": 公尺, "spec": 條件, "source": 資料來源}。"""
    spec = resolve(keyword)
    key = (round(lat, 3), round(lon, 3), spec["label"], spec["night"])
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        found, radius, source = hit[1]
    else:
        steps = (1500, 4000) if spec["label"] else (500, 1500, 3500)
        want = 5 if spec["label"] else SHOW
        found, radius, source = [], steps[0], ""
        for radius in steps:
            found, source = _search(lat, lon, spec, radius)
            if len(found) >= want:
                break
        _cache[key] = (time.monotonic(), (found, radius, source))
        if len(_cache) > 200:
            _cache.pop(next(iter(_cache)))
    items = _rank([dict(p) for p in found], lat, lon, spec, now)
    return {"items": items, "radius": radius, "spec": spec, "source": source}


def find(keyword: str = "", place: str | None = None, loc: dict | None = None, city: str = "高雄",
         now: datetime | None = None) -> dict:
    """找店家。place：使用者說的地點；loc：使用者的位置 {"lat", "lon", "acc"}；都沒有就用設定的城市。
    回傳 nearby() 的內容再加上 "where"（地點的說法）、"by"（place／loc／city）。"""
    if place:
        where, lat, lon = geocode(place)
        by = "place"
    elif loc:
        where, lat, lon, by = "你", float(loc["lat"]), float(loc["lon"]), "loc"
    else:
        where, lat, lon = geocode(city or "高雄")
        by = "city"
    result = nearby(lat, lon, keyword, now)
    return {**result, "where": where, "by": by, "lat": lat, "lon": lon}


# ── 給畫面、對話紀錄、朗讀的內容 ─────────────────────────────────
def distance_text(m: float) -> str:
    if m < 1000:
        return f"{max(10, round(m / 10) * 10)} 公尺"
    return f"{m / 1000:.1f} 公里"


def kind_text(p: dict) -> str:
    words = []
    for c in p["cuisine"]:
        zh = CUISINE_ZH.get(c.lower())
        if zh and zh not in words:
            words.append(zh)
    return "・".join(words[:2]) or AMENITY_ZH.get(p["amenity"], "餐廳")


def map_url(p: dict) -> str:
    """Google 地圖：有門牌地址就搜「店名 地址」（直接開到那家店）；沒有就以店的位置為中心搜店名
    （實測「店名 座標」這種寫法 Google 不會限定在附近）。"""
    if p["address"]:
        return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(f"{p['name']} {p['address']}")
    return f"https://www.google.com/maps/search/{urllib.parse.quote(p['name'], safe='')}/@{p['lat']:.6f},{p['lon']:.6f},18z"


WHAT = {"日式": "日式料理", "韓式": "韓式料理", "泰式": "泰式料理", "義式": "義式料理", "咖啡": "咖啡廳", "早餐": "早餐店",
        "飲料": "飲料店", "麵包": "麵包店", "速食": "速食店"}


def _what(spec) -> str:
    if not spec["label"]:
        return "宵夜" if spec["night"] else "美食"
    return WHAT.get(spec["label"], spec["label"])


def _where_text(r) -> str:
    if r["by"] == "loc":
        return "你附近"
    if r["by"] == "place":
        return f"{r['where']}附近"
    return f"{r['where']}市區"


def present(r: dict, note: str = "", now: datetime | None = None) -> dict:
    """整理成 {"overlay": 畫面, "text": 對話紀錄的完整清單, "spoken": 朗讀的短句}。
    note：為什麼不知道使用者的位置（雲端版：瀏覽器沒有允許等）；只在用設定的城市找時說明。"""
    items = r["items"][:SHOW]
    what = _what(r["spec"])
    where = _where_text(r)
    prefix = ""
    if r["by"] == "city":
        prefix = f"{note or '我不知道你的位置'}，先用{where}找。"
    if not items:
        far = distance_text(r["radius"]).replace(" ", "")
        text = f"{prefix}{where}{far}內沒有找到{what}的店家（OpenStreetMap 的資料）。可以換個種類或說地點再找一次。"
        return {"overlay": {"kind": "answer", "text": f"{where}沒有找到{what}"}, "text": text, "spoken": text}
    rows = []
    for p in items:
        hours = today_hours(p["hours"], now) if p["hours"] else ""
        rows.append({"name": p["name"], "kind": kind_text(p), "dist": distance_text(p["dist"]),
                     "walk": f"步行 {max(1, round(p['dist'] / 75))} 分" if p["dist"] <= 2000 else "",
                     "open": p["open"], "hours": hours, "url": map_url(p)})
    names = [x["name"] for x in rows[:3]]
    spoken = f"{prefix}{where}的{what}，推薦：{'、'.join(names)}。畫面上列出 {len(rows)} 家。"
    lines = []
    for i, x in enumerate(rows, 1):
        bits = [x["kind"], x["dist"]]
        if x["open"] is True:
            bits.append("營業中")
        elif x["open"] is False:
            bits.append("休息中")
        lines.append(f"{i}. {x['name']}（{'，'.join(bits)}）")
    text = (f"{prefix}{where}的{what}：\n" + "\n".join(lines)
            + "\n（資料來源：OpenStreetMap；點畫面上的店名可以開啟 Google 地圖）")
    radius = distance_text(r["radius"]).replace(" ", "")
    sub = {"loc": f"你的位置・{radius}內", "place": f"{r['where']}・{radius}內", "city": f"{r['where']}市區・{radius}內"}[r["by"]]
    title = f"附近{what}" if r["by"] != "place" else f"{r['where']}附近{what}"
    overlay = {"kind": "list", "title": title, "sub": sub, "items": rows, "text": spoken,
               "note": "資料來源：© OpenStreetMap 貢獻者・點店名開啟 Google 地圖"}
    return {"overlay": overlay, "text": text, "spoken": spoken}


# ── 桌面版的位置：Windows 定位服務（筆電通常有 Wi-Fi 定位；桌機多半沒有，就用設定的城市） ──
_WIN_PS = (
    "Add-Type -AssemblyName System.Device;"
    "$w=New-Object System.Device.Location.GeoCoordinateWatcher('Default');"
    "[void]$w.TryStart($true,[TimeSpan]::FromSeconds(2));"
    "$end=(Get-Date).AddSeconds(4);$nd=0;"
    "while((Get-Date) -lt $end -and $w.Status -ne 'Ready' -and $w.Status -ne 'Disabled' -and $w.Permission -ne 'Denied'"
    " -and $nd -lt 6){if($w.Status -eq 'NoData'){$nd++};Start-Sleep -Milliseconds 200};"
    "$c=$w.Position.Location;"
    "if(-not $c.IsUnknown){[string]::Format([Globalization.CultureInfo]::InvariantCulture,'{0},{1},{2}',"
    "$c.Latitude,$c.Longitude,$c.HorizontalAccuracy)};$w.Stop()"
)
_win_cache = [0.0, None]


def windows_location() -> dict | None:
    """Windows 的定位服務（要在 Windows 設定開啟「位置」）。拿不到就回傳 None；結果快取 10 分鐘。"""
    if sys.platform != "win32":
        return None
    if time.monotonic() - _win_cache[0] < CACHE_SECONDS and _win_cache[0]:
        return _win_cache[1]
    loc = None
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _WIN_PS],
                             capture_output=True, text=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        m = re.search(r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),(\d+(?:\.\d+)?|NaN)", out.stdout or "")
        if m:
            acc = float(m.group(3)) if m.group(3) != "NaN" else None
            if acc is None or acc <= 5000:                # 太粗略（例如只有國家）就不用
                loc = {"lat": float(m.group(1)), "lon": float(m.group(2)), "acc": acc}
    except Exception:
        loc = None
    _win_cache[:] = [time.monotonic(), loc]
    return loc
