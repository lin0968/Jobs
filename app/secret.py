"""API 金鑰：加密後存在 data/secrets.json。

Windows 用 DPAPI（CryptProtectData）加密：只有這台電腦的這個 Windows 帳號解得開，
檔案被複製到別台電腦也讀不出金鑰。其他系統（雲端版 Linux）沒有 DPAPI，只做 base64，
那邊靠檔案權限保護。
"""
import base64
import ctypes
import json
import sys

from .paths import DATA

FILE = DATA / "secrets.json"


def _dpapi(data: bytes, protect: bool) -> bytes:
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    # (輸入, 說明, 額外熵, 保留, 提示, 旗標 CRYPTPROTECT_UI_FORBIDDEN, 輸出)
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(dst)):
        raise OSError(ctypes.GetLastError(), "DPAPI 失敗")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(dst.pbData, ctypes.c_void_p))


def _load() -> dict:
    try:
        return json.loads(FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def get(name: str) -> str:
    """讀出金鑰；沒有或解不開（例如換了 Windows 帳號）就回空字串。"""
    value = _load().get(name, "")
    try:
        kind, _, data = value.partition(":")
        raw = base64.b64decode(data)
        if kind == "dpapi":
            return _dpapi(raw, protect=False).decode("utf-8")
        if kind == "plain":
            return raw.decode("utf-8")
    except (OSError, ValueError):
        pass
    return ""


def put(name: str, value: str):
    """存入金鑰；value 是空字串就刪除。"""
    items = _load()
    value = value.strip()
    if not value:
        items.pop(name, None)
    elif sys.platform == "win32":
        items[name] = "dpapi:" + base64.b64encode(_dpapi(value.encode("utf-8"), protect=True)).decode()
    else:
        items[name] = "plain:" + base64.b64encode(value.encode("utf-8")).decode()
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_name(FILE.name + ".tmp")
    tmp.write_text(json.dumps(items, indent=2), "utf-8")
    tmp.replace(FILE)
