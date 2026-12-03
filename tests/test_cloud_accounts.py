"""雲端版帳號測試：舊資料庫升級、註冊檢查、Email 不可重複、用 Email 登入、免註冊體驗、Google 登入（模擬 tokeninfo）。
不需要模型、不連網。

執行：.venv\\Scripts\\python.exe tests\\test_cloud_accounts.py
"""
import asyncio
import hashlib
import secrets
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cloud import accounts as A  # noqa: E402
from cloud.accounts import Accounts, AuthError  # noqa: E402

failures = []


def check(name, got, want):
    if got != want:
        failures.append(f"{name}: got {got!r}, want {want!r}")


def raises(name, fn, status=None, contains=None):
    try:
        fn()
    except AuthError as e:
        if status is not None and e.status != status:
            failures.append(f"{name}: status {e.status}, want {status} ({e})")
        if contains and contains not in str(e):
            failures.append(f"{name}: message {str(e)!r} does not contain {contains!r}")
        return e
    failures.append(f"{name}: did not raise")
    return None


tmp = Path(tempfile.mkdtemp(prefix="lc-accounts-"))

# ── 1. 舊版資料庫（只有 id、name、salt、hash、created）升級 ──
old = tmp / "old.db"
db = sqlite3.connect(str(old))
db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE COLLATE NOCASE, "
           "salt BLOB, hash BLOB, created REAL)")
db.execute("CREATE TABLE sessions (token TEXT PRIMARY KEY, user_id INTEGER, created REAL, seen REAL)")
salt = secrets.token_bytes(16)
db.execute("INSERT INTO users (name, salt, hash, created) VALUES (?, ?, ?, ?)",
           ("小明", salt, hashlib.scrypt(b"secret1", salt=salt, n=2 ** 14, r=8, p=1, dklen=32), time.time() - 86400 * 40))
db.execute("INSERT INTO sessions VALUES ('oldtoken', 1, ?, ?)", (time.time(), time.time()))
db.commit()
db.close()

acc = Accounts(old)
cols = {r[1] for r in acc.db.execute("PRAGMA table_info(users)")}
check("migration columns", {"email", "phone", "google_sub", "guest", "guest_turns"} <= cols, True)
check("old login", acc.login("小明", "secret1", "1.1.1.1"), (1, "小明"))
check("old session still valid", acc.lookup("oldtoken"), (1, "小明"))
check("old account not guest", acc.info(1)["guest"], False)
check("old account no guest turns limit", acc.use_guest_turn(1), None)
acc.db.close()
acc = Accounts(old)                         # 再開一次：不會重複 ALTER
check("reopen ok", acc.login("小明", "secret1", "1.1.1.1")[0], 1)

# ── 2. 註冊檢查 ──
raises("bad name", lambda: acc.register("a", "123456", "a@example.com"), 400)
raises("guest prefix reserved", lambda: acc.register("訪客-abc", "123456", "g@example.com"), 400, "訪客")
raises("short password", lambda: acc.register("小華", "123", "h@example.com"), 400, "密碼")
raises("email required", lambda: acc.register("小華", "123456", ""), 400, "Email")
raises("bad email", lambda: acc.register("小華", "123456", "not-an-email"), 400, "Email")
raises("bad email 2", lambda: acc.register("小華", "123456", "a@b"), 400, "Email")
raises("bad phone", lambda: acc.register("小華", "123456", "h@example.com", "12345"), 400, "手機")
raises("phone required", lambda: acc.register("小華", "123456", "h@example.com", "", phone_required=True), 400, "手機")
uid, name = acc.register("小華", "123456", "Hua@Example.com", "0912-345-678")
check("register", name, "小華")
row = acc.db.execute("SELECT email, phone, guest FROM users WHERE id = ?", (uid,)).fetchone()
check("email lowercased, phone normalised", row, ("hua@example.com", "+886912345678", 0))
raises("duplicate name (case)", lambda: acc.register("小華", "123456", "x@example.com"), 400, "名稱")
raises("duplicate email (case)", lambda: acc.register("小華2", "123456", "HUA@example.COM"), 400, "Email")
uid2, _ = acc.register("bob", "abcdef", "bob@example.com")          # 手機選填
check("phone optional stored NULL", acc.db.execute("SELECT phone FROM users WHERE id = ?", (uid2,)).fetchone()[0], None)
raises("duplicate name other case", lambda: acc.register("BOB", "abcdef", "bob2@example.com"), 400, "名稱")

# 手機號碼正規化
for raw, want in [("0912345678", "+886912345678"), ("0912 345 678", "+886912345678"), ("+886912345678", "+886912345678"),
                  ("+886 0912-345-678", "+886912345678"), ("00886912345678", "+886912345678"),
                  ("+81 90-1234-5678", "+819012345678"), ("+1 (415) 555-2671", "+14155552671"), ("", "")]:
    check(f"phone {raw!r}", A.normalize_phone(raw), want)
for bad in ["12345", "0212345678", "+886212345678", "091234567", "+0123456789", "abc", "+1234"]:
    raises(f"phone bad {bad!r}", lambda b=bad: A.normalize_phone(b), 400)

# ── 3. 登入（帳號名稱或 Email） ──
check("login by name", acc.login("小華", "123456", "2.2.2.2"), (uid, "小華"))
check("login by email (case)", acc.login("HUA@example.com", "123456", "2.2.2.2"), (uid, "小華"))
raises("wrong password", lambda: acc.login("hua@example.com", "nope", "2.2.2.2"), 401)
raises("unknown email", lambda: acc.login("nobody@example.com", "123456", "2.2.2.2"), 401)
for _ in range(10):
    try:
        acc.login("bob", "wrong", "3.3.3.3")
    except AuthError:
        pass
raises("rate limited", lambda: acc.login("bob", "abcdef", "3.3.3.3"), 429)

# ── 4. 免註冊體驗 ──
gid, gname = acc.create_guest("4.4.4.4")
check("guest name prefix", gname.startswith("訪客-"), True)
info = acc.info(gid)
check("guest info", (info["guest"], info["remaining"], info["turns"]), (True, 3, 3))
raises("guest cannot password-login", lambda: acc.login(gname, "", "4.4.4.4"), 401)
check("turn 1", acc.use_guest_turn(gid), (True, 2))
check("turn 2", acc.use_guest_turn(gid), (True, 1))
check("turn 3", acc.use_guest_turn(gid), (True, 0))
check("turn 4 exhausted", acc.use_guest_turn(gid), (False, 0))
check("remaining 0", acc.guest_remaining(gid), 0)
check("remaining for normal user", acc.guest_remaining(uid), None)
acc.create_guest("4.4.4.4")
acc.create_guest("4.4.4.4")
raises("guest per-IP limit", lambda: acc.create_guest("4.4.4.4"), 429)
gtok = acc.new_session(gid)
check("guest session", acc.lookup(gtok), (gid, gname))
# 24 小時後：登入失效、清除名單出現
acc.db.execute("UPDATE users SET created = ? WHERE id = ?", (time.time() - 25 * 3600, gid))
acc.db.commit()
check("expired guest session", acc.lookup(gtok), None)
check("expired guest listed", gid in acc.expired_guests(), True)
check("normal user never listed", uid in acc.expired_guests(), False)
acc.delete_user(gid)
check("guest deleted", acc.info(gid), None)
# 訪客轉成正式帳號（資料夾 id 不變）
acc2 = Accounts(tmp / "g2.db")
g3, _ = acc2.create_guest("6.6.6.6")
acc2.use_guest_turn(g3)
up_id, up_name = acc2.register("阿美", "pass1234", "mei@example.com", "", guest_id=g3)
check("upgrade keeps id", up_id, g3)
check("upgraded not guest", acc2.info(g3)["guest"], False)
check("upgraded unlimited", acc2.use_guest_turn(g3), None)
check("upgraded login", acc2.login("mei@example.com", "pass1234", "6.6.6.6"), (g3, "阿美"))
# 訪客登出：馬上算過期；正式帳號不受影響
g4, _ = acc2.create_guest("6.6.6.7")
acc2.expire_guest(g4)
acc2.expire_guest(g3)                       # g3 已經是正式帳號：不會被刪
check("logged-out guest expired", g4 in acc2.expired_guests(), True)
check("expire_guest ignores real account", g3 in acc2.expired_guests(), False)
# 註冊次數限制（同一個 IP 每小時 REGISTER_PER_IP 個）
acc4 = Accounts(tmp / "r.db")
for i in range(A.REGISTER_PER_IP):
    acc4.register(f"user{i}", "123456", f"u{i}@example.com", client="11.0.0.1")
raises("register per-IP limit", lambda: acc4.register("userX", "123456", "ux@example.com", client="11.0.0.1"), 429)
check("register other IP ok", acc4.register("userY", "123456", "uy@example.com", client="11.0.0.2")[1], "userY")
# Google 登入的失敗次數限制
for _ in range(A.MAX_FAILS):
    acc4.record_fail("12.0.0.1")
raises("google rate limit", lambda: acc4.check_rate("12.0.0.1"), 429)
acc4.check_rate("12.0.0.2")
# 全站每小時上限
acc3 = Accounts(tmp / "g3.db")
for i in range(A.GUEST_PER_HOUR):
    acc3.create_guest(f"10.0.{i // 200}.{i % 200}")
raises("guest global limit", lambda: acc3.create_guest("10.9.9.9"), 429)

# ── 5. Google：tokeninfo 檢查（模擬） ──
CID = "123-abc.apps.googleusercontent.com"
good = {"aud": CID, "iss": "https://accounts.google.com", "exp": str(int(time.time()) + 600), "sub": "1000001",
        "email": "Gina@Gmail.com", "email_verified": "true", "name": "Gina Lin"}


def fake(status, claims):
    async def fetch(url, params):
        check("tokeninfo url", url, A.GOOGLE_TOKENINFO)
        check("tokeninfo param", "id_token" in params, True)
        return status, claims
    return fetch


def verify(token, claims, status=200, cid=CID):
    return asyncio.run(A.verify_google_token(token, cid, fake(status, claims)))


TOKEN = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxIn0.c2ln"
check("google ok", verify(TOKEN, good), {"sub": "1000001", "email": "gina@gmail.com", "name": "Gina Lin"})
raises("google bad status", lambda: verify(TOKEN, {"error": "invalid_token"}, 400), 401)
raises("google wrong aud", lambda: verify(TOKEN, {**good, "aud": "other"}), 401)
raises("google wrong iss", lambda: verify(TOKEN, {**good, "iss": "evil.example.com"}), 401)
raises("google expired", lambda: verify(TOKEN, {**good, "exp": str(int(time.time()) - 5)}), 401)
raises("google unverified email", lambda: verify(TOKEN, {**good, "email_verified": "false"}), 401)
raises("google no client id", lambda: verify(TOKEN, good, cid=""), 401)
raises("google junk token", lambda: verify("bad token with spaces", good), 401)


async def broken(url, params):
    raise OSError("network down")
try:
    asyncio.run(A.verify_google_token(TOKEN, CID, broken))
    failures.append("google network error: did not raise")
except AuthError as e:
    check("google network error status", e.status, 502)

# ── 6. Google：建立、再次登入、連結既有帳號 ──
gid1, gname1, created = acc.google_login("1000001", "gina@gmail.com", "Gina Lin", client="7.7.7.7")
check("google new account", (gname1, created), ("Gina_Lin", True))
check("google again same account", acc.google_login("1000001", "gina@gmail.com", "Gina Lin")[:2], (gid1, gname1))
raises("google-only account password login", lambda: acc.login("Gina_Lin", "x", "7.7.7.7"), 401, "Google")
raises("google-only account by email", lambda: acc.login("gina@gmail.com", "", "7.7.7.7"), 401, "Google")
gid2, gname2, _ = acc.google_login("1000002", "other@gmail.com", "Gina Lin")
check("google unique name", gname2 != gname1 and gname2.startswith("Gina_Lin-"), True)
gid3, gname3, _ = acc.google_login("1000003", "x.y@gmail.com", "")
check("google name from email", gname3, "x_y")
# 已經用密碼註冊的 Email：要輸入密碼才連結
e = raises("link needs password", lambda: acc.google_login("2000001", "hua@example.com", "Hua"), 409)
check("link flag", e and e.extra.get("link"), True)
check("link user", e and e.extra.get("user"), "小華")
raises("link wrong password", lambda: acc.google_login("2000001", "hua@example.com", "Hua", password="bad", client="8.8.8.8"), 401)
check("link ok", acc.google_login("2000001", "hua@example.com", "Hua", password="123456", client="8.8.8.8")[:2], (uid, "小華"))
check("linked: google login direct", acc.google_login("2000001", "hua@example.com", "Hua")[:2], (uid, "小華"))
check("linked: password still works", acc.login("小華", "123456", "8.8.8.8"), (uid, "小華"))
raises("email linked to other google", lambda: acc.google_login("2000002", "hua@example.com", "Hua"), 409)
raises("register with google email", lambda: acc.register("新名字", "123456", "GINA@gmail.com"), 400, "Email")
# 訪客改用 Google：訪客帳號轉過去
gg, _ = acc2.create_guest("9.9.9.9")
check("guest → google keeps id", acc2.google_login("3000001", "new@gmail.com", "新朋友", guest_id=gg)[:3], (gg, "新朋友", True))
check("guest → google not guest", acc2.info(gg)["guest"], False)

print(f"{'FAIL' if failures else 'OK'}：{len(failures)} 個失敗")
for f in failures:
    print("  -", f)
sys.exit(1 if failures else 0)
