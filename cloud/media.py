"""雲端版的影音：在 YouTube／Bilibili／優酷搜尋，以及把音訊轉送給瀏覽器（手機背景播放、鎖定畫面控制用）。

- 搜尋：在 app/media.py（桌面版也用），這裡沿用同樣的名稱。
- 音訊轉送：播放時每個項目登記一個隨機代碼 /api/media/<代碼>（只有同一個帳號、6 小時內可用）。瀏覽器第一次要的時候
  才用 yt-dlp 解析出音訊網址（偏好 m4a/AAC，iPhone 也能播），伺服器用同一個 IPv4 位址去抓（YouTube 的網址綁定 IP），
  連同 Range 一起轉給瀏覽器。優酷擋 yt-dlp（錯誤 -6004），所以優酷只有內嵌影片、沒有音訊。
- 不是任意網址的代理：只轉送伺服器自己搜尋到的影片。
"""
import asyncio
import json
import mimetypes
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request

from app.media import (CHOICES, CN_ZONES, NAMES, PLATFORMS, PLAY_MODES, SEARCH, UA,  # noqa: F401  共用的搜尋
                       _bili_opener, _plain, _seconds, in_china, platform_order, search, search_bilibili,
                       search_youku, search_youtube)

TOKEN_TTL = 6 * 3600
RESOLVE_TTL = 50 * 60       # 解析出來的音訊網址多久後重新解析（YouTube 約 6 小時、Bilibili 約 2 小時會失效）
TOKENS_PER_ACCOUNT = 40
AUDIO_FORMAT = ("bestaudio[ext=m4a][protocol^=http][protocol!*=dash][protocol!*=m3u8]/"
                "bestaudio[acodec^=mp4a][protocol^=http][protocol!*=dash][protocol!*=m3u8]/"
                "bestaudio[ext=mp3][protocol^=http]/bestaudio[protocol^=http][protocol!*=dash][protocol!*=m3u8]")
MIME = {"m4a": "audio/mp4", "mp4": "audio/mp4", "m4s": "audio/mp4", "mp3": "audio/mpeg", "webm": "audio/webm",
        "opus": "audio/ogg", "ogg": "audio/ogg", "aac": "audio/aac"}
PASS_HEADERS = ("user-agent", "referer", "origin", "accept-language", "cookie")

mimetypes.add_type("application/manifest+json", ".webmanifest")     # PWA 設定檔（web/manifest.webmanifest）


# ── 音訊代碼與解析 ──────────────────────────────────────────────────
class MediaItem:
    def __init__(self, account: int, platform: str, page: str):
        self.token = secrets.token_urlsafe(18)
        self.account, self.platform, self.page = account, platform, page
        self.created = time.time()
        self.lock = threading.Lock()
        self.resolved = None        # {"url", "headers", "mime", "at"}
        self.error = None


_tokens: dict[str, MediaItem] = {}
_tokens_lock = threading.Lock()


def register(account: int, platform: str, page: str) -> str | None:
    """登記一個可以轉送音訊的項目，回傳網頁要用的網址；這個平台沒辦法取得音訊就回 None。"""
    if platform not in ("youtube", "bilibili") or not page:
        return None
    item = MediaItem(account, platform, page)
    now = time.time()
    with _tokens_lock:
        for k in [k for k, v in _tokens.items() if now - v.created > TOKEN_TTL]:
            del _tokens[k]
        mine = sorted((v for v in _tokens.values() if v.account == account), key=lambda v: v.created)
        for v in mine[:max(0, len(mine) - TOKENS_PER_ACCOUNT + 1)]:
            _tokens.pop(v.token, None)
        _tokens[item.token] = item
    return "/api/media/" + item.token


def lookup(token: str, account: int) -> MediaItem | None:
    with _tokens_lock:
        item = _tokens.get(token or "")
    if item is None or item.account != account or time.time() - item.created > TOKEN_TTL:
        return None
    return item


def token_of(url: str) -> str:
    return (url or "").rsplit("/", 1)[-1]


def _bili_json(url: str) -> dict:
    """帶 buvid Cookie 呼叫 Bilibili API；被擋 412 就換一組新的 Cookie 再試一次。"""
    for fresh in (False, True):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/",
                                                   "Accept": "application/json, text/plain, */*"})
        try:
            with _bili_opener(fresh).open(req, timeout=10) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 412 and not fresh:
                continue
            raise
        if data.get("code") == 0:
            return data.get("data") or {}
        if fresh:
            raise RuntimeError(f"Bilibili API 失敗（{data.get('code')} {data.get('message')}）")
    raise RuntimeError("Bilibili API 失敗")


def _resolve_bilibili(item: MediaItem) -> dict:
    """Bilibili 的音訊：用官方播放 API（view 取 cid → playurl 的 DASH 音軌）。
    機房 IP 用 yt-dlp 會被擋 412；官方 API 帶 buvid Cookie 就可以（和搜尋一樣）。"""
    m = re.search(r"(BV[0-9A-Za-z]{10})", item.page)
    if not m:
        raise RuntimeError("看不懂這個 Bilibili 網址")
    bvid = m.group(1)
    view = _bili_json("https://api.bilibili.com/x/web-interface/view?bvid=" + bvid)
    cid = view.get("cid") or ((view.get("pages") or [{}])[0]).get("cid")
    if not cid:
        raise RuntimeError("找不到這部影片的 cid")
    play = _bili_json(f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}&fnval=16&fnver=0&fourk=0")
    audios = ((play.get("dash") or {}).get("audio")) or []
    if not audios:
        raise RuntimeError("這部影片沒有可用的音軌")
    best = max(audios, key=lambda a: a.get("bandwidth") or 0)
    url = best.get("baseUrl") or best.get("base_url") or ((best.get("backupUrl") or best.get("backup_url") or [None])[0])
    if not url:
        raise RuntimeError("找不到音訊網址")
    return {"url": url, "headers": {"User-Agent": UA, "Referer": "https://www.bilibili.com/"},
            "mime": "audio/mp4", "at": time.time(), "duration": view.get("duration")}


def resolve(item: MediaItem, force: bool = False) -> dict:
    """用 yt-dlp 找出音訊的實際網址（同一個項目同時只解析一次）。失敗丟例外。
    Bilibili 先用官方 API（機房 IP 也能用），不行才用 yt-dlp。"""
    with item.lock:
        r = item.resolved
        if r and not force and time.time() - r["at"] < RESOLVE_TTL:
            return r
        if item.platform == "bilibili":
            try:
                item.resolved, item.error = _resolve_bilibili(item), None
                return item.resolved
            except Exception as e:
                item.error = str(e)[:200]          # 再試 yt-dlp
        from yt_dlp import YoutubeDL
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 15,
                "format": AUDIO_FORMAT, "source_address": "0.0.0.0"}     # 固定用 IPv4：轉送時也用 IPv4 去抓
        try:
            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(item.page, download=False)
        except Exception as e:
            item.error = str(e)[:200]
            raise
        f = (info.get("requested_formats") or [info])[0]
        if not f.get("url"):
            raise RuntimeError("找不到音訊網址")
        headers = {k: v for k, v in (f.get("http_headers") or info.get("http_headers") or {}).items()
                   if k.lower() in PASS_HEADERS}
        if item.platform == "bilibili":
            headers.setdefault("Referer", "https://www.bilibili.com/")
        ext = (f.get("ext") or "").lower()
        item.resolved = {"url": f["url"], "headers": headers, "mime": MIME.get(ext, "audio/mp4"), "at": time.time(),
                         "duration": info.get("duration")}
        item.error = None
        return item.resolved


YT_BLOCK_TTL = 30 * 60      # YouTube 擋了這台伺服器的 IP 之後，多久內不再試（直接改用 Bilibili 的聲音）
YT_BLOCKED = re.compile(r"not a bot|Sign in to confirm|HTTP Error 429", re.I)
_yt = {"blocked_until": 0.0}


def youtube_audio_blocked() -> bool:
    return time.time() < _yt["blocked_until"]


def check_audio(url: str, account: int) -> bool:
    """先解析一次音訊網址（結果留在項目裡，播放時不用再等）；拿不到回 False。
    YouTube 常擋機房 IP（要求「證明不是機器人」）：遇到就記下來，30 分鐘內不再試。"""
    item = lookup(token_of(url), account)
    if item is None:
        return False
    try:
        resolve(item)
        return True
    except Exception as e:
        if item.platform == "youtube" and YT_BLOCKED.search(str(e)):
            _yt["blocked_until"] = time.time() + YT_BLOCK_TTL
        return False


def prefetch(url: str, account: int):
    """手機等會用音訊播放的裝置：先在背景解析第一首，按播放時就不用等。"""
    item = lookup(token_of(url), account)
    if item is not None:
        threading.Thread(target=lambda: _quiet(resolve, item), name="media-prefetch", daemon=True).start()


def _quiet(fn, *args):
    try:
        fn(*args)
    except Exception:
        pass


# ── 轉送（aiohttp，在網頁伺服器的事件迴圈裡）────────────────────────────
class MediaProxy:
    def __init__(self):
        self.client = None

    async def _client(self):
        import aiohttp
        if self.client is None or self.client.closed:
            self.client = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(family=socket.AF_INET, limit=64, ttl_dns_cache=300),
                timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=30), auto_decompress=False)
        return self.client

    async def close(self):
        if self.client is not None and not self.client.closed:
            await self.client.close()

    async def _size(self, client, info: dict) -> int | None:
        """檔案總長度（Akamai 的 CDN 只接受有結尾的 Range，所以要先知道總長度）。網址失效丟 PermissionError。"""
        if info.get("size"):
            return info["size"]
        headers = {**info["headers"], "Range": "bytes=0-1", "Accept-Encoding": "identity"}
        async with client.get(info["url"], headers=headers, allow_redirects=True) as r:
            if r.status in (403, 404, 410):
                raise PermissionError(r.status)
            total = (r.headers.get("Content-Range") or "").rpartition("/")[2]
            if r.status == 206 and total.isdigit():
                info["size"] = int(total)
            elif r.status == 200 and (r.headers.get("Content-Length") or "").isdigit():
                info["size"] = int(r.headers["Content-Length"])
        return info.get("size")

    async def handle(self, request, account: int):
        from aiohttp import ClientError, web
        item = lookup(request.match_info.get("token", ""), account)
        if item is None:
            return web.json_response({"error": "這個播放連結已經失效。"}, status=404)
        wanted = parse_range(request.headers.get("Range", ""))
        if wanted is False:
            return web.json_response({"error": "不支援的 Range。"}, status=416)
        loop = asyncio.get_running_loop()
        client = await self._client()
        up = info = span = size = None
        for attempt in (0, 1):
            try:
                info = await loop.run_in_executor(None, resolve, item, attempt == 1)
            except Exception as e:
                return web.json_response({"error": f"無法取得音訊：{str(e)[:120]}"}, status=502)
            try:
                size = await self._size(client, info)
                if not size:
                    raise RuntimeError("不知道檔案長度")
                span = bounded(wanted, size)
                if span is None:
                    return web.Response(status=416, headers={"Content-Range": f"bytes */{size}"})
                # 一律用有結尾的 Range 去抓：YouTube 沒有 Range 的請求會被限速，Bilibili（Akamai）只接受有結尾的 Range
                headers = {**info["headers"], "Range": f"bytes={span[0]}-{span[1]}", "Accept-Encoding": "identity"}
                up = await client.get(info["url"], headers=headers, allow_redirects=True)
            except PermissionError:
                up = None
            except (ClientError, asyncio.TimeoutError, RuntimeError) as e:
                if attempt:
                    return web.json_response({"error": f"無法連到影音平台：{str(e)[:120]}"}, status=502)
                up = None
            if up is not None and up.status in (403, 404, 410):
                up.release()
                up = None
            if up is not None:
                break
            info.pop("size", None)          # 網址過期或被換了：重新解析一次
        if up is None:
            return web.json_response({"error": "無法取得音訊。"}, status=502)
        if up.status >= 400:
            status = up.status
            up.release()
            return web.json_response({"error": f"影音平台拒絕（{status}）"}, status=502)
        resp = web.StreamResponse(status=206 if wanted else 200)
        resp.headers["Content-Length"] = str(span[1] - span[0] + 1)
        if wanted:
            resp.headers["Content-Range"] = f"bytes {span[0]}-{span[1]}/{size}"
        resp.headers["Content-Type"] = info["mime"]
        resp.headers["Accept-Ranges"] = "bytes"
        resp.headers["Cache-Control"] = "private, no-store"
        try:
            await resp.prepare(request)
            if request.method != "HEAD":
                async for chunk in up.content.iter_chunked(64 * 1024):
                    await resp.write(chunk)
            await resp.write_eof()
        except (ConnectionResetError, ClientError, asyncio.TimeoutError, RuntimeError):
            pass                            # 瀏覽器中途不要了（拖動進度、換歌）：很常見
        finally:
            up.release()
        return resp


def parse_range(header: str):
    """「bytes=a-b」「bytes=a-」「bytes=-n」→ (a, b)、(a, None)、(None, n)；沒有 Range → None；看不懂 → False。"""
    header = (header or "").strip()
    if not header:
        return None
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.replace(" ", ""))
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return False                        # 多段 Range 之類的：不支援
    a = int(m.group(1)) if m.group(1) else None
    b = int(m.group(2)) if m.group(2) else None
    if a is not None and b is not None and b < a:
        return False
    return a, b


def bounded(wanted, size: int):
    """把瀏覽器要的 Range 換成 [起點, 終點]（含終點）；超出檔案範圍回 None。"""
    if wanted is None:
        return 0, size - 1
    a, b = wanted
    if a is None:                           # 最後 n 個位元組
        return (max(0, size - b), size - 1) if b else None
    if a >= size:
        return None
    return a, min(size - 1, b if b is not None else size - 1)


PROXY = MediaProxy()
