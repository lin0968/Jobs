"""網頁伺服器（aiohttp，在自己的執行緒跑 asyncio）：網頁、帳號 API、設定頁 API、WebSocket。協定見 PROTOCOL.md。

Session 的東西一律透過 QtBridge 交給 Qt 主執行緒處理；麥克風、相機的二進位資料直接放進該 Session 的佇列（執行緒安全）。
"""
import asyncio
import json
import threading
from functools import partial
from pathlib import Path

from aiohttp import WSMsgType, web

from .accounts import AuthError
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
        r.add_get("/api/me", self.me)
        r.add_get("/api/panel", self.panel)
        r.add_post("/api/panel", self.panel_post)
        r.add_get("/api/chatlog", self.chatlog)
        r.add_get("/api/reports", self.reports)
        r.add_get("/api/reports/{file}", self.report)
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
        loop = asyncio.get_running_loop()
        try:
            uid, name = await loop.run_in_executor(None, self.accounts.register,
                                                   str(data.get("username") or ""), str(data.get("password") or ""))
        except AuthError as e:
            return web.json_response({"error": str(e)}, status=e.status)
        return self._logged_in(request, uid, name)

    async def login(self, request):
        data = await self._json(request)
        loop = asyncio.get_running_loop()
        try:
            uid, name = await loop.run_in_executor(None, self.accounts.login, str(data.get("username") or ""),
                                                   str(data.get("password") or ""), self._client(request))
        except AuthError as e:
            return web.json_response({"error": str(e)}, status=e.status)
        return self._logged_in(request, uid, name)

    def _logged_in(self, request, uid: int, name: str):
        token = self.accounts.new_session(uid)
        resp = web.json_response({"ok": True, "user": name})
        resp.set_cookie(COOKIE, token, max_age=COOKIE_DAYS * 86400, httponly=True, samesite="Lax",
                        secure=self._secure(request), path="/")
        return resp

    async def logout(self, request):
        token = request.cookies.get(COOKIE)
        user = self.accounts.lookup(token)
        self.accounts.logout(token)
        if user is not None:
            uid = user[0]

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
        return web.json_response({"user": user[1]})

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
