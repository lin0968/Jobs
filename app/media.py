"""影音搜尋：YouTube／Bilibili／優酷（桌面版與雲端版共用，只用標準函式庫＋選用的 yt-dlp）。

- YouTube：有 yt-dlp 就用它的 ytsearch（只抓清單，快）；沒有或失敗時改抓 YouTube 搜尋結果網頁裡的 ytInitialData。
- Bilibili：官方網頁搜尋 API（先向 /x/frontend/finger/spi 取得 buvid3 Cookie，否則會被擋 412；yt-dlp 的 bilisearch 現在就是被擋）。
- 優酷：search.youku.com 的搜尋 API（純 HTTP、不用登入）。
每筆結果：{"platform", "id", "title", "duration"（秒或 None）, "thumb", "page", "embed"}。
HTTPS 一律用 app/net.py 的憑證設定：新的 Windows 電腦的根憑證是「用到才下載」，直接用 urllib 會驗證失敗。
"""
import html
import http.cookiejar
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import net

PLATFORMS = ("youtube", "bilibili", "youku")
NAMES = {"youtube": "YouTube", "bilibili": "Bilibili", "youku": "優酷"}
CHOICES = ("auto",) + PLATFORMS
PLAY_MODES = ("auto", "video", "audio")
# 中國大陸的時區（台灣 Asia/Taipei、香港 Asia/Hong_Kong、澳門 Asia/Macau 不算）
CN_ZONES = {"Asia/Shanghai", "Asia/Urumqi", "Asia/Chongqing", "Asia/Chungking", "Asia/Harbin", "Asia/Kashgar", "PRC"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def in_china(tz: str, lang: str = "") -> bool:
    """用瀏覽器的時區判斷是不是在中國大陸；沒有時區才看語言。"""
    tz = (tz or "").strip()
    if tz:
        return tz in CN_ZONES
    return (lang or "").strip().lower() in ("zh-cn", "zh-hans-cn")


def platform_order(pref: str, china: bool) -> list[str]:
    """偏好的平台排第一，其餘依地區排成備用順序（找不到或不能播時依序改用）。"""
    rest = ["bilibili", "youku", "youtube"] if china else ["youtube", "bilibili", "youku"]
    first = pref if pref in PLATFORMS else ("youku" if china else "youtube")
    return [first] + [p for p in rest if p != first]


def _seconds(text) -> int | None:
    """「4:30」「03:55」「1:02:03」或數字 → 秒數。"""
    if isinstance(text, (int, float)):
        return int(text) or None
    parts = str(text or "").strip().split(":")
    try:
        nums = [int(p) for p in parts if p != ""]
    except ValueError:
        return None
    if not nums:
        return None
    total = 0
    for n in nums:
        total = total * 60 + n
    return total or None


def _plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


# ── 搜尋 ────────────────────────────────────────────────────────────
def _youtube_item(vid: str, title: str, duration) -> dict:
    return {"platform": "youtube", "id": vid, "title": title or "", "duration": _seconds(duration),
            "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "page": f"https://www.youtube.com/watch?v={vid}", "embed": f"https://www.youtube.com/embed/{vid}"}


def search_youtube(query: str, count: int = 10) -> list[dict]:
    try:
        from yt_dlp import YoutubeDL
    except ImportError:
        return search_youtube_page(query, count)
    if not os.environ.get("SSL_CERT_FILE") and net.CA_FILE.exists():
        # yt-dlp 沒有 certifi 時用 Python 預設的憑證：加上程式附的根憑證清單（同 app/net.py 的理由）
        os.environ["SSL_CERT_FILE"] = str(net.CA_FILE)
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "socket_timeout": 15}
    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{count}:{query}", download=False)
    except Exception:
        return search_youtube_page(query, count)        # yt-dlp 太舊（YouTube 改版）或出錯：改抓搜尋網頁
    return [_youtube_item(e["id"], e.get("title"), e.get("duration"))
            for e in info.get("entries") or [] if e and e.get("id")]


def search_youtube_page(query: str, count: int = 10) -> list[dict]:
    """不用 yt-dlp：抓 YouTube 搜尋結果網頁（只要影片），解析網頁裡的 ytInitialData。"""
    url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query, "sp": "EgIQAQ=="})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
                                               "Cookie": "SOCS=CAI"})     # 歐洲 IP 不跳 Cookie 同意頁
    with net.urlopen(req, timeout=15) as r:
        page = r.read().decode("utf-8", "replace")
    m = re.search(r"(?:var ytInitialData|window\[\"ytInitialData\"\])\s*=\s*(\{.+?\});\s*</script>", page, re.S)
    if not m:
        raise RuntimeError("看不懂 YouTube 搜尋結果網頁（可能改版了）")
    out, seen = [], set()

    def visit(node, depth=0):
        if depth > 40 or len(out) >= count:
            return
        if isinstance(node, dict):
            v = node.get("videoRenderer")
            if isinstance(v, dict) and isinstance(v.get("videoId"), str):
                vid = v["videoId"]
                if vid not in seen:
                    seen.add(vid)
                    title = "".join(r.get("text", "") for r in (v.get("title") or {}).get("runs") or [])
                    out.append(_youtube_item(vid, title, (v.get("lengthText") or {}).get("simpleText")))
                return
            for x in node.values():
                visit(x, depth + 1)
        elif isinstance(node, list):
            for x in node:
                visit(x, depth + 1)
    visit(json.loads(m.group(1)))
    return out


_bili = {"jar": None, "at": 0.0}
_bili_lock = threading.Lock()


def _opener(jar):
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                       urllib.request.HTTPSHandler(context=net.context()))


def _bili_opener(fresh: bool = False):
    """帶 buvid3／buvid4 Cookie 的連線（Bilibili 沒有這兩個 Cookie 的請求會被風控擋 412）。"""
    with _bili_lock:
        if fresh or _bili["jar"] is None or time.time() - _bili["at"] > 12 * 3600:
            jar = http.cookiejar.CookieJar()
            opener = _opener(jar)
            req = urllib.request.Request("https://api.bilibili.com/x/frontend/finger/spi",
                                         headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/"})
            with opener.open(req, timeout=10) as r:
                data = json.loads(r.read()).get("data") or {}
            for name, key in (("buvid3", "b_3"), ("buvid4", "b_4")):
                if data.get(key):
                    jar.set_cookie(http.cookiejar.Cookie(0, name, data[key], None, False, ".bilibili.com", True, True,
                                                         "/", True, False, None, False, None, None, {}))
            _bili["jar"], _bili["at"] = jar, time.time()
        return _opener(_bili["jar"])


def search_bilibili(query: str, count: int = 10) -> list[dict]:
    url = ("https://api.bilibili.com/x/web-interface/search/type?search_type=video&page=1&keyword="
           + urllib.parse.quote(query))
    data = None
    for fresh in (False, True):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://search.bilibili.com/",
                                                   "Accept": "application/json, text/plain, */*",
                                                   "Accept-Language": "zh-CN,zh;q=0.9"})
        try:
            with _bili_opener(fresh).open(req, timeout=10) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 412 and not fresh:
                continue
            raise
        if data.get("code") == 0:
            break
        if fresh:
            raise RuntimeError(f"Bilibili 搜尋失敗（{data.get('code')} {data.get('message')}）")
    out = []
    for e in ((data or {}).get("data") or {}).get("result") or []:
        bvid = e.get("bvid")
        if e.get("type") not in (None, "video") or not bvid:
            continue
        pic = e.get("pic") or ""
        out.append({"platform": "bilibili", "id": bvid, "title": _plain(e.get("title")), "duration": _seconds(e.get("duration")),
                    "thumb": ("https:" + pic) if pic.startswith("//") else pic,
                    "page": f"https://www.bilibili.com/video/{bvid}",
                    "embed": f"https://player.bilibili.com/player.html?bvid={bvid}&autoplay=1&high_quality=1&danmaku=0"})
        if len(out) >= count:
            break
    return out


def search_youku(query: str, count: int = 10) -> list[dict]:
    params = {"keyword": query, "userAgent": UA, "site": 1, "categories": 0, "ftype": 0, "ob": 0, "pg": 1}
    req = urllib.request.Request("https://search.youku.com/api/search?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": UA, "Referer": "https://so.youku.com/",
                                          "Accept": "application/json, text/plain, */*", "Accept-Language": "zh-CN,zh;q=0.9"})
    with net.urlopen(req, timeout=10) as r:
        data = json.loads(r.read())
    out, seen = [], set()

    def visit(node, depth=0):
        if depth > 8 or len(out) >= count:
            return
        if isinstance(node, dict):
            vid = node.get("videoId")
            title = ((node.get("titleDTO") or {}).get("displayName")) if isinstance(node.get("titleDTO"), dict) else None
            if isinstance(vid, str) and title and vid not in seen and re.fullmatch(r"[A-Za-z0-9=]{8,24}", vid):
                seen.add(vid)
                shot = node.get("screenShotDTO") or {}
                out.append({"platform": "youku", "id": vid, "title": _plain(title),
                            "duration": _seconds(shot.get("rightBottomText")), "thumb": shot.get("thumbUrl") or "",
                            "page": f"https://v.youku.com/v_show/id_{vid}.html",
                            "embed": f"https://player.youku.com/embed/{vid}?autoplay=true"})
                return
            for v in node.values():
                visit(v, depth + 1)
        elif isinstance(node, list):
            for v in node:
                visit(v, depth + 1)
    visit(data.get("pageComponentList") or data)
    return out


SEARCH = {"youtube": search_youtube, "bilibili": search_bilibili, "youku": search_youku}


def search(platform: str, query: str, count: int = 10) -> list[dict]:
    return SEARCH[platform](query, count)
