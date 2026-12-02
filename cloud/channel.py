"""一個帳號的所有網頁連線（同一帳號可以開好幾個分頁）。任何執行緒都可以呼叫 send_*。

最後開麥克風的分頁是「音訊分頁」（owner）：只用它的麥克風，朗讀與提示音也只送給它；其他分頁只同步畫面。
也提供桌面版 Server／Hub 用到的介面（hub.publish、start、stop），所以 host.py 的 _push 不用改。
"""
import asyncio
import json
import threading
import time
from itertools import count

_ids = count(1)


class Conn:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.id = next(_ids)
        self.loop = loop
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=600)

    def put(self, item):
        def _put():
            try:
                self.queue.put_nowait(item)
            except asyncio.QueueFull:       # 網路太慢跟不上：丟掉，畫面狀態下一則會補上
                pass
        try:
            self.loop.call_soon_threadsafe(_put)
        except RuntimeError:                # 事件迴圈已關閉（伺服器結束中）
            pass


class Channel:
    def __init__(self):
        self.conns: dict[int, Conn] = {}
        self.owner: int | None = None
        self.lock = threading.Lock()
        self.state_text = "null"
        self.ever_connected = False
        self.last_seen = time.monotonic()
        self.hub = self                     # host.py：self.server.hub.publish(...)

    # ── 連線管理（網頁伺服器呼叫）──────────────────────────────────────
    def add(self, conn: Conn):
        with self.lock:
            self.conns[conn.id] = conn
            self.ever_connected = True
            self.last_seen = time.monotonic()
        conn.put(json.dumps({"t": "state", "state": json.loads(self.state_text)}, ensure_ascii=False))
        conn.put(json.dumps({"t": "owner", "audio": False}))

    def remove(self, conn: Conn) -> bool:
        """回傳被移除的是不是音訊分頁。"""
        with self.lock:
            self.conns.pop(conn.id, None)
            self.last_seen = time.monotonic()
            was_owner = self.owner == conn.id
            if was_owner:
                self.owner = None
        return was_owner

    def set_owner(self, conn_id: int | None):
        with self.lock:
            old, self.owner = self.owner, conn_id if conn_id in self.conns else None
            targets = {i: self.conns.get(i) for i in {old, self.owner} if i is not None}
        for i, c in targets.items():
            if c is not None:
                c.put(json.dumps({"t": "owner", "audio": i == self.owner}))

    @property
    def connected(self) -> int:
        with self.lock:
            return len(self.conns)

    @property
    def has_owner(self) -> bool:
        return self.owner is not None

    # ── 送出 ────────────────────────────────────────────────────────
    def _targets(self, to):
        with self.lock:
            if to == "owner":
                c = self.conns.get(self.owner) if self.owner is not None else None
                return [c] if c else []
            if isinstance(to, int):
                c = self.conns.get(to)
                return [c] if c else []
            return list(self.conns.values())

    def send_json(self, obj: dict, to=None):
        text = json.dumps(obj, ensure_ascii=False)
        for c in self._targets(to):
            c.put(text)

    def send_binary(self, data: bytes, to="owner"):
        for c in self._targets(to):
            c.put(data)

    def publish(self, event: str, text: str):
        """桌面版 Hub 的介面：state（畫面狀態 JSON 字串）、level（音量）、bye。"""
        if event == "state":
            self.state_text = text
            msg = '{"t": "state", "state": ' + text + "}"
        elif event == "level":
            msg = '{"t": "level", "v": ' + text + "}"
        else:
            msg = json.dumps({"t": event})
        for c in self._targets(None):
            c.put(msg)

    # 桌面版 Server 的介面
    def start(self):
        pass

    def stop(self):
        pass
