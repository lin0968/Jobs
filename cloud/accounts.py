"""帳號：SQLite 存帳號名稱與密碼雜湊（scrypt），登入後發一組隨機 token 放在 Cookie。"""
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

NAME = re.compile(r"^[\w\-]{2,32}$")     # \w 包含中文、英文字母、數字、底線
MIN_PASSWORD = 6
SESSION_DAYS = 30
MAX_FAILS = 10                           # 10 分鐘內失敗這麼多次就暫停登入
FAIL_WINDOW = 600


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


class Accounts:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.Lock()
        self.fails: dict[str, list[float]] = {}
        with self.lock, self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                            "name TEXT UNIQUE COLLATE NOCASE, salt BLOB, hash BLOB, created REAL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER, "
                            "created REAL, seen REAL)")

    # ── 註冊、登入 ──────────────────────────────────────────────────
    def register(self, name: str, password: str) -> tuple[int, str]:
        name = (name or "").strip()
        if not NAME.match(name):
            raise AuthError("帳號名稱要 2～32 個字，只能用中英文、數字、底線或減號。")
        if len(password or "") < MIN_PASSWORD:
            raise AuthError(f"密碼至少要 {MIN_PASSWORD} 個字。")
        salt = secrets.token_bytes(16)
        digest = _hash(password, salt)
        with self.lock:
            try:
                with self.db:
                    cur = self.db.execute("INSERT INTO users (name, salt, hash, created) VALUES (?, ?, ?, ?)",
                                          (name, salt, digest, time.time()))
            except sqlite3.IntegrityError:
                raise AuthError("這個帳號名稱已經有人用了。") from None
        return cur.lastrowid, name

    def login(self, name: str, password: str, client: str) -> tuple[int, str]:
        name = (name or "").strip()
        keys = [f"ip:{client}", f"name:{name.lower()}"]
        now = time.time()
        with self.lock:
            for k in keys:
                self.fails[k] = [t for t in self.fails.get(k, []) if now - t < FAIL_WINDOW]
            if any(len(self.fails[k]) >= MAX_FAILS for k in keys):
                raise AuthError("嘗試太多次了，請 10 分鐘後再試。", 429)
            row = self.db.execute("SELECT id, name, salt, hash FROM users WHERE name = ?", (name,)).fetchone()
        ok = row is not None and hmac.compare_digest(_hash(password or "", row[2]), row[3])
        if not ok:
            with self.lock:
                for k in keys:
                    self.fails[k].append(now)
            raise AuthError("帳號或密碼不對。", 401)
        return row[0], row[1]

    # ── 登入狀態 ────────────────────────────────────────────────────
    def new_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.lock, self.db:
            self.db.execute("INSERT INTO sessions (token, user_id, created, seen) VALUES (?, ?, ?, ?)",
                            (token, user_id, now, now))
        return token

    def lookup(self, token: str | None) -> tuple[int, str] | None:
        if not token:
            return None
        now = time.time()
        with self.lock:
            row = self.db.execute("SELECT s.user_id, u.name, s.seen FROM sessions s JOIN users u ON u.id = s.user_id "
                                  "WHERE s.token = ?", (token,)).fetchone()
            if row is None:
                return None
            if now - row[2] > SESSION_DAYS * 86400:
                with self.db:
                    self.db.execute("DELETE FROM sessions WHERE token = ?", (token,))
                return None
            if now - row[2] > 3600:                 # 用了就延長，一小時更新一次就好
                with self.db:
                    self.db.execute("UPDATE sessions SET seen = ? WHERE token = ?", (now, token))
        return row[0], row[1]

    def logout(self, token: str | None):
        if token:
            with self.lock, self.db:
                self.db.execute("DELETE FROM sessions WHERE token = ?", (token,))
