"""網頁伺服器（aiohttp，在自己的執行緒跑 asyncio）：網頁、帳號 API、設定頁 API、WebSocket。協定見 PROTOCOL.md。

Session 的東西一律透過 QtBridge 交給 Qt 主執行緒處理；麥克風、相機的二進位資料直接放進該 Session 的佇列（執行緒安全）。
"""
import asyncio
import json
import os
import threading
from functools import partial
from pathlib import Path

from aiohttp import WSMsgType, web

from .accounts import GUEST_HOURS, GUEST_TURNS, AuthError, verify_google_token
from . import media
from .channel import Conn
from .session import list_reports, report_file

COOKIE = "lc_session"
COOKIE_DAYS = 30
NO_CACHE = (".html", ".js", ".css")


class WebServer:
    def __init__(self, host: str, port: int, accounts, sessions, bridge, hub, web_dir: Path):
        self.host, self.port = host, port
        self.accounts, self.sessions, self.bridge, self.hub = accounts, sessions, bridge, hub
        self.web_dir = web_dir
        # 登入方式（環境變數，見 README-cloud.md）：Google 登入的用戶端 ID（沒設定就不顯示 Google 按鈕）、免註冊體驗、手機必填
        self.google_client_id = os.environ.get("LOCALCHAT_GOOGLE_CLIENT_ID", "").strip()
        self.guest_enabled = os.environ.get("LOCALCHAT_GUEST", "1").strip().lower() not in ("0", "false", "no", "off")
        self.phone_required = os.environ.get("LOCALCHAT_PHONE_REQUIRED", "0").strip().lower() in ("1", "true", "yes", "on")
        self.loop = None
        self.runner = None
        self.thread = None
        self.started = threading.Event()
        self.error = None

    # ── 啟動、結束 ──────────────────────────────────────────────────
    def start(self, timeout: float = 15):
        self.thread = threading.Thread(target=self._serve, name="web", daemon=True)
        self.thread.start()
        if not self.started.wait(timeout):
            raise RuntimeError("網頁伺服器啟動逾時")
        if self.error:
            raise RuntimeError(f"網頁伺服器啟動失敗：{self.error}")

    def _serve(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._setup())
        except Exception as e:
            self.error = str(e) or type(e).__name__
            self.started.set()
            return
        self.started.set()
        self.loop.run_forever()

    async def _setup(self):
        app = web.Application(client_max_size=2 * 1024 * 1024)
        r = app.router
        r.add_get("/", self.index)
        r.add_get("/index.html", self.to_index)          # index.html 是桌面版的頁面
        r.add_get("/healthz", self.healthz)
        r.add_post("/api/register", self.register)
        r.add_post("/api/login", self.login)
        r.add_post("/api/logout", self.logout)
        r.add_get("/api/config", self.config)
        r.add_post("/api/guest", self.guest)
        r.add_post("/api/google", self.google)
        r.add_get("/api/me", self.me)
        r.add_get("/api/panel", self.panel)
        r.add_post("/api/panel", self.panel_post)
        r.add_get("/api/chatlog", self.chatlog)
        r.add_get("/api/reports", self.reports)
        r.add_get("/api/reports/{file}", self.report)
        r.add_get("/api/media/{token}", self.media)      # 音樂／影片的音訊轉送（手機背景播放），見 media.py
        r.add_get("/ws", self.ws)
        r.add_static("/", self.web_dir, show_index=False)
        app.on_response_prepare.append(self._headers)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        await web.TCPSite(self.runner, self.host, self.port).start()

    def stop(self):
        if self.loop is None:
            return

        async def shutdown():
            await media.PROXY.close()
            if self.runner is not None:
                await self.runner.cleanup()
        try:
            asyncio.run_coroutine_threadsafe(shutdown(), self.loop).result(10)
        except Exception:
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)

    @staticmethod
    async def _headers(request, response):
        if request.path.endswith(NO_CACHE) or request.path == "/":
            response.headers["Cache-Control"] = "no-cache"      # 更新程式後重新整理就拿到新版
        response.headers.setdefault("X-Content-Type-Options", "nosniff")

    # ── 登入狀態 ────────────────────────────────────────────────────
    def _user(self, request):
        return self.accounts.lookup(request.cookies.get(COOKIE))

    @staticmethod
    def _secure(request) -> bool:
        return request.secure or request.headers.get("X-Forwarded-Proto", "").lower() == "https"

    @staticmethod
    def _client(request) -> str:
        forwarded = request.headers.get("X-Forwarded-For", "")
        return forwarded.split(",")[0].strip() or (request.remote or "")

    async def _session(self, request):
        user = self._user(request)
        if user is None:
            raise web.HTTPUnauthorized(text=json.dumps({"error": "請先登入。"}), content_type="application/json")
        uid, name = user
        return uid, name, await self.bridge.run(lambda: self.sessions.get(uid, name))

    @staticmethod
    async def _json(request) -> dict:
        try:
            data = await request.json()
        except (ValueError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    # ── 頁面 ────────────────────────────────────────────────────────
    async def index(self, request):
        if self._user(request) is None:
            raise web.HTTPFound("/login.html")
        return web.FileResponse(self.web_dir / "cloud.html")

    @staticmethod
    async def to_index(_request):
        raise web.HTTPFound("/")

    async def healthz(self, _request):
        return web.json_response({**self.hub.states, "sessions": len(self.sessions.items),
                                  "errors": self.hub.errors})

    # ── 帳號 ────────────────────────────────────────────────────────
    async def register(self, request):
        data = await self._json(request)
        if data.get("agree") is not True:
            return web.json_response({"error": "請先閱讀並勾選同意「隱私權與資料保密說明」。"}, status=400)
        guest_id = self._guest_id(request)          # 體驗中按「註冊」：把訪客帳號轉成正式帳號（資料保留）
        loop = asyncio.get_running_loop()
        try:
            uid, name = await loop.run_in_executor(None, partial(
                self.accounts.register, str(data.get("username") or ""), str(data.get("password") or ""),
                str(data.get("email") or ""), str(data.get("phone") or ""), phone_required=self.phone_required,
                guest_id=guest_id, client=self._client(request)))
        except AuthError as e:
            return self._auth_error(e)
        if uid == guest_id:
            self._renamed(uid, name)
        return self._logged_in(request, uid, name)

    async def login(self, request):
        data = await self._json(request)
        loop = asyncio.get_running_loop()
        try:
            uid, name = await loop.run_in_executor(None, self.accounts.login, str(data.get("username") or ""),
                                                   str(data.get("password") or ""), self._client(request))
        except AuthError as e:
            return self._auth_error(e)
        return self._logged_in(request, uid, name)

    def _logged_in(self, request, uid: int, name: str, max_age: int = COOKIE_DAYS * 86400, **extra):
        old = request.cookies.get(COOKIE)
        if old:
            self.accounts.logout(old)               # 換帳號或訪客轉正式帳號：舊的登入狀態作廢
        token = self.accounts.new_session(uid)
        resp = web.json_response({"ok": True, "user": name, **extra})
        resp.set_cookie(COOKIE, token, max_age=max_age, httponly=True, samesite="Lax",
                        secure=self._secure(request), path="/")
        return resp

    @staticmethod
    def _auth_error(e: AuthError):
        return web.json_response({"error": str(e), **e.extra}, status=e.status)

    def _guest_id(self, request) -> int | None:
        user = self._user(request)
        return user[0] if user is not None and self.accounts.is_guest(user[0]) else None

    def _renamed(self, uid: int, name: str):
        """訪客轉成正式帳號：開著的 Session 繼續用（對話、設定都在），只換名稱。"""
        def apply():
            s = self.sessions.peek(uid)
            if s is not None:
                s.account_name = name
                s.channel.send_json({"t": "guest", "guest": False, "remaining": None})
        self.bridge.submit(apply)

    async def config(self, _request):
        """登入頁要知道的設定（公開）：Google 登入的用戶端 ID（本來就是公開的值）、有沒有免註冊體驗、手機是否必填。"""
        return web.json_response({"google_client_id": self.google_client_id, "guest": self.guest_enabled,
                                  "guest_turns": GUEST_TURNS, "guest_hours": GUEST_HOURS,
                                  "phone_required": self.phone_required})

    async def guest(self, request):
        """免註冊體驗：建立暫時的訪客帳號並登入（已經登入就沿用原本的帳號）。"""
        if not self.guest_enabled:
            return web.json_response({"error": "目前沒有開放免註冊體驗，請註冊帳號。"}, status=403)
        user = self._user(request)
        if user is not None:
            return web.json_response({"ok": True, "user": user[1]})
        loop = asyncio.get_running_loop()
        try:
            uid, name = await loop.run_in_executor(None, self.accounts.create_guest, self._client(request))
        except AuthError as e:
            return self._auth_error(e)
        return self._logged_in(request, uid, name, max_age=GUEST_HOURS * 3600, guest=True)

    async def google(self, request):
        """Google 登入：網頁拿到的 ID token 交給 Google 的 tokeninfo 確認，通過後建立或連結帳號。"""
        if not self.google_client_id:
            return web.json_response({"error": "這個網站沒有設定 Google 登入。"}, status=404)
        data = await self._json(request)
        client = self._client(request)
        try:
            self.accounts.check_rate(client)
            claims = await verify_google_token(str(data.get("credential") or ""), self.google_client_id)
        except AuthError as e:
            if e.status == 401:
                self.accounts.record_fail(client)
            return self._auth_error(e)
        password = data.get("password")
        guest_id = self._guest_id(request)
        loop = asyncio.get_running_loop()
        try:
            uid, name, created = await loop.run_in_executor(None, partial(
                self.accounts.google_login, claims["sub"], claims["email"], claims["name"],
                password=str(password) if password else None, client=client, guest_id=guest_id))
        except AuthError as e:
            return self._auth_error(e)
        if uid == guest_id:
            self._renamed(uid, name)
        return self._logged_in(request, uid, name, created=created)

    async def logout(self, request):
        token = request.cookies.get(COOKIE)
        user = self.accounts.lookup(token)
        self.accounts.logout(token)
        if user is not None:
            uid = user[0]
            self.accounts.expire_guest(uid)         # 訪客登出後就回不來了（沒有密碼）：下一輪清理就刪掉

            def bye():
                s = self.sessions.peek(uid)
                if s is not None:
                    s.channel.send_json({"t": "bye", "reason": "logout"})
            self.bridge.submit(bye)
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE, path="/")
        return resp

    async def me(self, request):
        user = self._user(request)
        if user is None:
            return web.json_response({"error": "請先登入。"}, status=401)
        # {"user", "guest", "email", "google"}；訪客另外有 remaining（還可以對話幾次）、turns、expires
        return web.json_response(self.accounts.info(user[0]) or {"user": user[1], "guest": False})

    # ── 設定頁、對話紀錄、報告 ──────────────────────────────────────────
    async def panel(self, request):
        _uid, _name, s = await self._session(request)
        return web.json_response(await self.bridge.run(s.panel))

    async def panel_post(self, request):
        _uid, _name, s = await self._session(request)
        data = await self._json(request)
        return web.json_response(await self.bridge.run(lambda: s.panel_apply(data)))

    async def chatlog(self, request):
        _uid, _name, s = await self._session(request)
        return web.json_response(await self.bridge.run(lambda: list(s.chat_log)))

    async def reports(self, request):
        user = self._user(request)
        if user is None:
            return web.json_response({"error": "請先登入。"}, status=401)
        return web.json_response(list_reports(self.sessions.root / str(user[0])))

    async def report(self, request):
        user = self._user(request)
        if user is None:
            return web.json_response({"error": "請先登入。"}, status=401)
        path = report_file(self.sessions.root / str(user[0]), request.match_info["file"])
        if path is None:
            return web.json_response({"error": "找不到這份報告。"}, status=404)
        resp = web.FileResponse(path, headers={"Content-Type": "text/markdown; charset=utf-8"})
        if request.query.get("download"):
            from urllib.parse import quote
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(path.name)}"
        return resp

    async def media(self, request):
        """只有播放時登記這個代碼的帳號能用（代碼 6 小時後失效）。"""
        user = self._user(request)
        if user is None:
            return web.json_response({"error": "請先登入。"}, status=401)
        return await media.PROXY.handle(request, user[0])

    # ── WebSocket ───────────────────────────────────────────────────
    async def ws(self, request):
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=8 * 1024 * 1024)
        await ws.prepare(request)
        user = self._user(request)
        if user is None:
            await ws.close(code=4401, message=b"login required")
            return ws
        uid, name = user
        try:
            session = await self.bridge.run(lambda: self.sessions.get(uid, name), timeout=60)
        except Exception:
            await ws.close(code=1011, message=b"session failed")
            return ws
        conn = Conn(asyncio.get_running_loop())
        session.channel.add(conn)

        async def writer():
            try:
                while True:
                    item = await conn.queue.get()
                    if isinstance(item, bytes):
                        await ws.send_bytes(item)
                    else:
                        await ws.send_str(item)
            except (ConnectionResetError, RuntimeError, asyncio.CancelledError):
                pass

        task = asyncio.create_task(writer())
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except ValueError:
                        continue
                    if isinstance(data, dict) and data.get("t") != "ping":
                        self.bridge.submit(partial(session.on_client, conn.id, data))
                elif msg.type == WSMsgType.BINARY and msg.data and session.channel.owner == conn.id:
                    kind, payload = msg.data[0], msg.data[1:]
                    if kind == 0x01:
                        session.mic.feed(payload)
                    elif kind == 0x02:
                        session.camera.set_frame(payload)
        finally:
            was_owner = session.channel.remove(conn)
            self.bridge.submit(partial(session.on_disconnect, conn.id, was_owner))
            task.cancel()
        return ws
