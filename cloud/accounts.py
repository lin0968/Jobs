"""帳號：SQLite 存帳號名稱、Email、手機與密碼雜湊（scrypt），登入後發一組隨機 token 放在 Cookie。

另外兩種帳號：
  - 免註冊體驗（訪客）：沒有密碼，只能對話 GUEST_TURNS 次，GUEST_HOURS 小時後連同資料刪除；
    體驗中按「註冊」會直接把這個帳號轉成正式帳號（資料保留）
  - Google 登入：用 Google 驗證過的 Email／sub 建立或連結帳號；連結到已經用密碼註冊的帳號時，要先輸入一次那個帳號的密碼
"""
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
# Email：常見寫法即可（網域至少要有一個點）；不寄驗證信，所以這裡只擋明顯打錯的
EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@"
                   r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
PHONE_STRIP = re.compile(r"[\s\-().]")
GUEST_PREFIX = "訪客"                    # 訪客帳號名稱：訪客-xxxxxx；一般註冊不能用這個開頭
GUEST_TURNS = 3                          # 免註冊體驗可以對話幾次
GUEST_HOURS = 24                         # 訪客帳號保留多久（之後刪除帳號與資料夾）
GUEST_PER_IP = 3                         # 同一個 IP 每小時最多建立幾個訪客帳號
GUEST_PER_HOUR = 30                      # 全部加起來每小時最多幾個（擋大量建立）
REGISTER_PER_IP = 10                     # 同一個 IP 每小時最多註冊幾個帳號
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
GOOGLE_TOKENINFO = "https://oauth2.googleapis.com/tokeninfo"

# 舊版資料庫（只有 id、name、salt、hash、created）開啟時自動補上的欄位；舊帳號照常登入
NEW_COLUMNS = (
    ("email", "TEXT COLLATE NOCASE"),
    ("phone", "TEXT"),
    ("google_sub", "TEXT"),
    ("guest", "INTEGER NOT NULL DEFAULT 0"),
    ("guest_turns", "INTEGER NOT NULL DEFAULT 0"),
)


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400, **extra):
        super().__init__(message)
        self.status = status
        self.extra = extra          # 額外回傳給網頁的欄位（例如 Google 連結要輸入密碼：link、user）


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


def normalize_email(email: str) -> str:
    """回傳小寫的 Email；格式不對丟 AuthError。"""
    email = (email or "").strip()
    if not email:
        raise AuthError("請輸入 Email。")
    if len(email) > 254 or not EMAIL.match(email) or ".." in email:
        raise AuthError("Email 格式不對，請再檢查一次（例如 name@example.com）。")
    return email.lower()


def normalize_phone(phone: str) -> str:
    """手機號碼統一存成國際格式（+886912345678）。台灣手機 09 開頭 10 碼；其他國家要加國碼（+ 或 00 開頭）。
    空字串回傳空字串；格式不對丟 AuthError。"""
    raw = PHONE_STRIP.sub("", (phone or "").strip())
    if not raw:
        return ""
    if raw.startswith("00"):
        raw = "+" + raw[2:]
    if re.fullmatch(r"09\d{8}", raw):
        return "+886" + raw[1:]
    if raw.startswith("+886"):
        rest = raw[4:]
        if rest.startswith("0"):            # 常見寫法 +886 0912…：去掉多的 0
            rest = rest[1:]
        if re.fullmatch(r"9\d{8}", rest):
            return "+886" + rest
        raise AuthError("台灣手機號碼是 09 開頭的 10 碼（例如 0912345678）。")
    if re.fullmatch(r"\+[1-9]\d{7,14}", raw):
        return raw
    raise AuthError("手機號碼格式不對：台灣手機請填 09 開頭的 10 碼，其他國家請加國碼（例如 +81…）。")


def check_google_claims(claims: dict, client_id: str, now: float | None = None) -> dict:
    """檢查 Google tokeninfo 回傳的內容：aud、iss、exp、email_verified。通過回傳 {sub, email, name}。"""
    now = time.time() if now is None else now
    if not isinstance(claims, dict) or not client_id:
        raise AuthError("Google 登入驗證失敗，請再試一次。", 401)
    if claims.get("aud") != client_id:
        raise AuthError("Google 登入驗證失敗（用戶端不符）。", 401)
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise AuthError("Google 登入驗證失敗（發行者不符）。", 401)
    try:
        exp = float(claims.get("exp"))
    except (TypeError, ValueError):
        exp = 0
    if exp <= now:
        raise AuthError("Google 登入已經過期，請再按一次 Google 登入。", 401)
    sub = str(claims.get("sub") or "")
    email = str(claims.get("email") or "").strip().lower()
    if not sub or not email:
        raise AuthError("Google 帳號沒有提供 Email，無法登入。", 401)
    if str(claims.get("email_verified")).lower() != "true":
        raise AuthError("這個 Google 帳號的 Email 還沒有驗證，無法登入。", 401)
    return {"sub": sub, "email": email, "name": str(claims.get("name") or claims.get("given_name") or "")}


async def verify_google_token(token: str, client_id: str, fetch=None) -> dict:
    """向 Google 確認 ID token（https://oauth2.googleapis.com/tokeninfo）。fetch(url, params) → (狀態碼, dict)，測試時可以換掉。"""
    token = (token or "").strip()
    if not token or len(token) > 4096 or not re.fullmatch(r"[A-Za-z0-9_\-.]+", token):
        raise AuthError("Google 登入驗證失敗，請再試一次。", 401)
    fetch = fetch or _fetch_json
    try:
        status, claims = await fetch(GOOGLE_TOKENINFO, {"id_token": token})
    except Exception:
        raise AuthError("暫時無法向 Google 確認登入，請稍後再試。", 502) from None
    if status != 200:
        raise AuthError("Google 登入驗證失敗，請再試一次。", 401)
    return check_google_claims(claims, client_id)


async def _fetch_json(url: str, params: dict) -> tuple[int, dict]:
    import aiohttp
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as http:
        async with http.get(url, params=params) as r:
            try:
                data = await r.json(content_type=None)
            except ValueError:
                data = {}
            return r.status, data if isinstance(data, dict) else {}


class Accounts:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.Lock()
        self.fails: dict[str, list[float]] = {}
        self.guest_made: dict[str, list[float]] = {}
        self.registered: dict[str, list[float]] = {}
        with self.lock, self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                            "name TEXT UNIQUE COLLATE NOCASE, salt BLOB, hash BLOB, created REAL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER, "
                            "created REAL, seen REAL)")
            self._migrate()

    def _migrate(self):
        """舊資料庫補欄位（ALTER TABLE ADD COLUMN 不動既有資料）＋唯一索引。"""
        have = {row[1] for row in self.db.execute("PRAGMA table_info(users)")}
        for column, decl in NEW_COLUMNS:
            if column not in have:
                self.db.execute(f"ALTER TABLE users ADD COLUMN {column} {decl}")
        # NULL 不算重複：舊帳號、訪客沒有 Email 都沒問題
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users (email COLLATE NOCASE)")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google ON users (google_sub)")
        self.db.execute("CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id)")

    # ── 次數限制（記在記憶體裡）───────────────────────────────────────
    @staticmethod
    def _recent(store: dict, key: str, window: float, now: float) -> list[float]:
        """（持有 lock）這個 key 在 window 秒內的紀錄（順便清掉舊的）。"""
        store[key] = [t for t in store.get(key, []) if now - t < window]
        return store[key]

    def _limited(self, store: dict, keys: list[str], limit: int, window: float, now: float) -> bool:
        return any(len(self._recent(store, k, window, now)) >= limit for k in keys)

    def check_rate(self, client: str):
        """登入類的操作（Google 登入）前先檢查：這個 IP 失敗太多次就暫停。"""
        with self.lock:
            if self._limited(self.fails, [f"ip:{client}"], MAX_FAILS, FAIL_WINDOW, time.time()):
                raise AuthError("嘗試太多次了，請 10 分鐘後再試。", 429)

    def record_fail(self, client: str):
        with self.lock:
            self.fails.setdefault(f"ip:{client}", []).append(time.time())

    def _check_password(self, row, password: str, keys: list[str], now: float):
        """row = (id, name, salt, hash)；密碼不對就記一次失敗並丟 AuthError。"""
        ok = row is not None and row[2] is not None and row[3] is not None \
            and hmac.compare_digest(_hash(password or "", row[2]), row[3])
        if not ok:
            with self.lock:
                for k in keys:
                    self.fails.setdefault(k, []).append(now)
            raise AuthError("帳號或密碼不對。", 401)

    # ── 註冊、登入 ──────────────────────────────────────────────────
    def register(self, name: str, password: str, email: str = "", phone: str = "",
                 phone_required: bool = False, guest_id: int | None = None, client: str = "") -> tuple[int, str]:
        """註冊。guest_id：目前登入的是訪客帳號時，直接把它轉成正式帳號（設定、記憶、對話都保留）。"""
        name = (name or "").strip()
        if not NAME.match(name):
            raise AuthError("帳號名稱要 2～32 個字，只能用中英文、數字、底線或減號。")
        if name.startswith(GUEST_PREFIX):
            raise AuthError(f"帳號名稱不能用「{GUEST_PREFIX}」開頭，請換一個。")
        if len(password or "") < MIN_PASSWORD:
            raise AuthError(f"密碼至少要 {MIN_PASSWORD} 個字。")
        if len(password) > 128:
            raise AuthError("密碼最多 128 個字。")
        email = normalize_email(email)
        phone = normalize_phone(phone)
        if phone_required and not phone:
            raise AuthError("請輸入手機號碼。")
        salt = secrets.token_bytes(16)
        digest = _hash(password, salt)
        now = time.time()
        with self.lock:
            if self._limited(self.registered, [f"ip:{client}"], REGISTER_PER_IP, 3600, now):
                raise AuthError("這個網路註冊太多帳號了，請稍後再試。", 429)
            self._check_unique(name, email, exclude=guest_id)
            try:
                with self.db:
                    if guest_id is not None and self._is_guest(guest_id):
                        self.db.execute("UPDATE users SET name = ?, salt = ?, hash = ?, email = ?, phone = ?, guest = 0, "
                                        "guest_turns = 0, created = ? WHERE id = ?",
                                        (name, salt, digest, email, phone or None, now, guest_id))
                        return guest_id, name
                    cur = self.db.execute("INSERT INTO users (name, salt, hash, email, phone, created) "
                                          "VALUES (?, ?, ?, ?, ?, ?)", (name, salt, digest, email, phone or None, now))
            except sqlite3.IntegrityError:
                raise AuthError("這個帳號名稱或 Email 已經有人用了。") from None
            self.registered.setdefault(f"ip:{client}", []).append(now)
        return cur.lastrowid, name

    def _check_unique(self, name: str, email: str, exclude: int | None = None):
        """（持有 lock）名稱、Email 不分大小寫不能重複。"""
        skip = -1 if exclude is None else exclude
        if self.db.execute("SELECT 1 FROM users WHERE name = ? AND id != ?", (name, skip)).fetchone():
            raise AuthError("這個帳號名稱已經有人用了。")
        if email and self.db.execute("SELECT 1 FROM users WHERE email = ? AND id != ?", (email, skip)).fetchone():
            raise AuthError("這個 Email 已經註冊過了，請直接登入（也可以用 Email 登入）。")

    def login(self, name: str, password: str, client: str) -> tuple[int, str]:
        """用帳號名稱或 Email 登入（有 @ 就當 Email）。"""
        name = (name or "").strip()
        keys = [f"ip:{client}", f"name:{name.lower()}"]
        now = time.time()
        by_email = "@" in name
        with self.lock:
            if self._limited(self.fails, keys, MAX_FAILS, FAIL_WINDOW, now):
                raise AuthError("嘗試太多次了，請 10 分鐘後再試。", 429)
            row = self.db.execute("SELECT id, name, salt, hash, google_sub, guest FROM users WHERE "
                                  + ("email = ?" if by_email else "name = ?"), (name,)).fetchone()
        if row is not None and row[3] is None and row[4] and not row[5]:
            raise AuthError("這個帳號是用 Google 註冊的，請按「使用 Google 帳號登入」。", 401)
        self._check_password(row[:4] if row is not None and not row[5] else None, password, keys, now)
        return row[0], row[1]

    # ── 免註冊體驗（訪客）────────────────────────────────────────────
    def create_guest(self, client: str) -> tuple[int, str]:
        now = time.time()
        keys = [f"ip:{client}", "*"]
        with self.lock:
            if len(self._recent(self.guest_made, "*", 3600, now)) >= GUEST_PER_HOUR:
                raise AuthError("現在體驗的人太多了，請稍後再試，或直接註冊帳號。", 429)
            if len(self._recent(self.guest_made, keys[0], 3600, now)) >= GUEST_PER_IP:
                raise AuthError("這個網路已經建立太多體驗帳號了，請直接註冊帳號（免費）。", 429)
            for _ in range(20):
                name = f"{GUEST_PREFIX}-{secrets.token_hex(3)}"
                try:
                    with self.db:
                        cur = self.db.execute("INSERT INTO users (name, created, guest, guest_turns) VALUES (?, ?, 1, 0)",
                                              (name, now))
                    break
                except sqlite3.IntegrityError:
                    continue
            else:
                raise AuthError("建立體驗帳號失敗，請再試一次。", 500)
            for k in keys:
                self.guest_made[k].append(now)
        return cur.lastrowid, name

    def _is_guest(self, user_id: int) -> bool:
        row = self.db.execute("SELECT guest FROM users WHERE id = ?", (user_id,)).fetchone()
        return bool(row and row[0])

    def is_guest(self, user_id: int) -> bool:
        with self.lock:
            return self._is_guest(user_id)

    def guest_remaining(self, user_id: int) -> int | None:
        """訪客還可以對話幾次；不是訪客回傳 None。"""
        with self.lock:
            row = self.db.execute("SELECT guest, guest_turns FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or not row[0]:
            return None
        return max(0, GUEST_TURNS - row[1])

    def use_guest_turn(self, user_id: int) -> tuple[bool, int] | None:
        """訪客說了一句話：還有次數就扣一次，回傳 (True, 剩下幾次)；用完了回傳 (False, 0)；不是訪客回傳 None（不限次數）。"""
        with self.lock, self.db:
            row = self.db.execute("SELECT guest, guest_turns FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row or not row[0]:
                return None
            if row[1] >= GUEST_TURNS:
                return False, 0
            self.db.execute("UPDATE users SET guest_turns = guest_turns + 1 WHERE id = ?", (user_id,))
            return True, GUEST_TURNS - row[1] - 1

    def expired_guests(self, hours: float = GUEST_HOURS) -> list[int]:
        cutoff = time.time() - hours * 3600
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT id FROM users WHERE guest = 1 AND created < ?", (cutoff,))]

    def expire_guest(self, user_id: int):
        """訪客登出：讓它馬上算過期，下一輪清理（每分鐘）就連資料一起刪除；正式帳號不受影響。"""
        with self.lock, self.db:
            self.db.execute("UPDATE users SET created = 0 WHERE id = ? AND guest = 1", (user_id,))

    def delete_user(self, user_id: int):
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            self.db.execute("DELETE FROM users WHERE id = ?", (user_id,))

    # ── Google 登入 ─────────────────────────────────────────────────
    def google_login(self, sub: str, email: str, display: str = "", password: str | None = None,
                     client: str = "", guest_id: int | None = None) -> tuple[int, str, bool]:
        """Google 驗證過的 sub／email → (帳號 id, 名稱, 是否新建立)。
        已經連結過（sub 相同）：直接登入。同 Email 的帳號是用密碼註冊的：要輸入那個帳號的密碼才連結（避免別人先用你的 Email 註冊來搶帳號）。
        都沒有：建立新帳號（目前是訪客的話直接把訪客帳號轉過去，資料保留）。"""
        email = (email or "").strip().lower()
        now = time.time()
        with self.lock:
            row = self.db.execute("SELECT id, name FROM users WHERE google_sub = ?", (sub,)).fetchone()
            if row is not None:
                return row[0], row[1], False
            other = self.db.execute("SELECT id, name, salt, hash, google_sub FROM users WHERE email = ?", (email,)).fetchone()
        if other is not None:
            if other[4]:
                raise AuthError("這個 Email 已經連結另一個 Google 帳號了。", 409)
            if not password:
                raise AuthError(f"這個 Email 已經註冊過帳號「{other[1]}」。請輸入那個帳號的密碼，連結後就能用 Google 登入。",
                                409, link=True, user=other[1])
            keys = [f"ip:{client}", f"name:{other[1].lower()}"]
            with self.lock:
                if self._limited(self.fails, keys, MAX_FAILS, FAIL_WINDOW, now):
                    raise AuthError("嘗試太多次了，請 10 分鐘後再試。", 429)
            self._check_password(other[:4], password, keys, now)
            with self.lock, self.db:
                self.db.execute("UPDATE users SET google_sub = ? WHERE id = ?", (sub, other[0]))
            return other[0], other[1], False
        with self.lock:
            name = self._free_name(display, email)
            try:
                with self.db:
                    if guest_id is not None and self._is_guest(guest_id):
                        self.db.execute("UPDATE users SET name = ?, email = ?, google_sub = ?, guest = 0, guest_turns = 0, "
                                        "created = ? WHERE id = ?", (name, email, sub, now, guest_id))
                        return guest_id, name, True
                    cur = self.db.execute("INSERT INTO users (name, email, google_sub, created) VALUES (?, ?, ?, ?)",
                                          (name, email, sub, now))
            except sqlite3.IntegrityError:
                raise AuthError("建立帳號失敗，請再試一次。", 409) from None
        return cur.lastrowid, name, True

    def _free_name(self, display: str, email: str) -> str:
        """（持有 lock）從 Google 名稱或 Email 前半段做出一個合規、沒人用的帳號名稱。"""
        def clean(s: str) -> str:
            s = re.sub(r"[^\w\-]+", "_", s or "").strip("_-")[:28]
            return "" if s.startswith(GUEST_PREFIX) else s
        base = clean(display)
        if len(base) < 2:
            base = clean(email.split("@")[0])
        if len(base) < 2:
            base = "google"
        name = base
        for _ in range(50):
            if not self.db.execute("SELECT 1 FROM users WHERE name = ?", (name,)).fetchone():
                return name
            name = f"{base}-{secrets.randbelow(9000) + 1000}"
        return f"g-{secrets.token_hex(6)}"

    # ── 帳號資料 ────────────────────────────────────────────────────
    def info(self, user_id: int) -> dict | None:
        """給 /api/me：名稱、是否訪客、剩下幾次、Email、有沒有連結 Google。"""
        with self.lock:
            row = self.db.execute("SELECT name, email, google_sub, guest, guest_turns, created FROM users WHERE id = ?",
                                  (user_id,)).fetchone()
        if row is None:
            return None
        out = {"user": row[0], "guest": bool(row[3]), "email": row[1] or "", "google": bool(row[2])}
        if row[3]:
            out.update(remaining=max(0, GUEST_TURNS - row[4]), turns=GUEST_TURNS,
                       expires=int(row[5] + GUEST_HOURS * 3600))
        return out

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
            row = self.db.execute("SELECT s.user_id, u.name, s.seen, u.guest, u.created FROM sessions s "
                                  "JOIN users u ON u.id = s.user_id WHERE s.token = ?", (token,)).fetchone()
            if row is None:
                return None
            expired = now - row[2] > SESSION_DAYS * 86400 or (row[3] and now - row[4] > GUEST_HOURS * 3600)
            if expired:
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
