"""Ssun JOBS 網頁介面的本機伺服器（只用標準函式庫，不依賴 Qt）。

  GET  /            網頁（web/ 資料夾裡的靜態檔）
  GET  /events      Server-Sent Events：event: state（完整畫面狀態）、event: level（麥克風音量）
  GET  /api/state   目前的畫面狀態
  POST /api/action  觸控動作（JSON），交給 on_action 處理

只接受本機連線（聽 127.0.0.1，網址用 localhost），/events 與 /api/* 需要網址上的 t=存取碼，免得別的程式亂送指令。
直接執行 `python -m app.jobs.server` 會開一個只有示範畫面的伺服器（網址加 ?demo=ui-01…）。
"""
import json
import mimetypes
import queue
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".woff2": "font/woff2", ".json": "application/json"}


class Hub:
    """記住最新狀態，並把狀態變化推給所有連上的網頁。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.clients: list[queue.Queue] = []
        self.state_json = "{}"
        self.last_seen = 0.0           # 最後一次有網頁連著的時間（判斷視窗是不是被關了）
        self.ever_connected = False

    def publish(self, event: str, data):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        with self.lock:
            if event == "state":
                self.state_json = text
            for q in self.clients:
                if q.qsize() < 200:
                    q.put((event, text))

    def subscribe(self) -> queue.Queue:
        q = queue.Queue()
        with self.lock:
            self.clients.append(q)
            self.ever_connected = True
            self.last_seen = time.monotonic()
            q.put(("state", self.state_json))
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)
            self.last_seen = time.monotonic()

    @property
    def connected(self) -> int:
        with self.lock:
            return len(self.clients)


class Server:
    def __init__(self, web_dir: Path, on_action=lambda data: None, port: int = 0):
        self.web = web_dir.resolve()
        self.token = secrets.token_urlsafe(16)
        self.hub = Hub()
        self.on_action = on_action
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):     # 不在主控台印每個請求
                pass

            def _query(self):
                parts = urllib.parse.urlsplit(self.path)
                return parts.path, urllib.parse.parse_qs(parts.query)

            def _authorized(self, query) -> bool:
                return secrets.compare_digest((query.get("t") or [""])[0], outer.token)

            def _send(self, code: int, body: bytes, ctype: str = "application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path, query = self._query()
                if path == "/events":
                    if not self._authorized(query):
                        return self._send(403, b"{}")
                    return self._events()
                if path == "/api/state":
                    if not self._authorized(query):
                        return self._send(403, b"{}")
                    return self._send(200, outer.hub.state_json.encode("utf-8"))
                name = "index.html" if path in ("/", "") else urllib.parse.unquote(path.lstrip("/"))
                file = (outer.web / name).resolve()
                if outer.web not in file.parents or not file.is_file():      # 不能讀 web 資料夾以外的檔案
                    return self._send(404, b"not found", "text/plain")
                ctype = TYPES.get(file.suffix.lower()) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                self._send(200, file.read_bytes(), ctype)

            def do_POST(self):
                path, query = self._query()
                if path != "/api/action" or not self._authorized(query):
                    return self._send(403, b"{}")
                length = min(int(self.headers.get("Content-Length") or 0), 65536)
                try:
                    data = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._send(400, b"{}")
                if isinstance(data, dict):
                    outer.on_action(data)
                self._send(200, b"{}")

            def _events(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                q = outer.hub.subscribe()
                try:
                    while True:
                        try:
                            event, text = q.get(timeout=2)   # ping 要勤一點：寫入失敗才知道網頁關了
                            payload = f"event: {event}\ndata: {text}\n\n"
                        except queue.Empty:
                            payload = ": ping\n\n"          # 保持連線，也順便發現網頁已關閉
                        self.wfile.write(payload.encode("utf-8"))
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    pass
                finally:
                    outer.hub.unsubscribe(q)
                    self.close_connection = True    # 網頁已斷線，不要再等下一個請求（否則會印出連線重設錯誤）

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        # 網址用 localhost 不用 127.0.0.1：YouTube 內嵌播放器在 127.0.0.1 的網頁裡幾乎每支音樂影片都回錯誤 150（不能嵌入）
        return f"http://localhost:{self.port}/?t={self.token}"

    def start(self):
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


if __name__ == "__main__":
    import sys
    web = Path(__file__).resolve().parents[2] / "web"
    srv = Server(web, port=int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    srv.start()
    print(f"demo: http://127.0.0.1:{srv.port}/?demo=ui-01", flush=True)
    srv.thread.join()
