"""繁簡轉換與朗讀前的文字清理。

Windows 用內建的 LCMapStringEx（不需額外套件）；其他系統（雲端版的 Linux）用 OpenCC。
"""
import re
import sys

if sys.platform == "win32":
    import ctypes

    _TRADITIONAL = 0x04000000
    _SIMPLIFIED = 0x02000000

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.LCMapStringEx.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_int,
                                   ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    _k32.LCMapStringEx.restype = ctypes.c_int

    def _map(text: str, flag: int) -> str:
        if not text:
            return text
        n = _k32.LCMapStringEx("zh-TW", flag, text, len(text), None, 0, None, None, None)
        if n == 0:
            return text
        buf = ctypes.create_unicode_buffer(n)
        if _k32.LCMapStringEx("zh-TW", flag, text, len(text), buf, n, None, None, None) == 0:
            return text
        return buf[:n]

    def to_traditional(text: str) -> str:
        return _map(text, _TRADITIONAL)

    def to_simplified(text: str) -> str:
        return _map(text, _SIMPLIFIED)
else:
    from opencc import OpenCC

    _s2t, _t2s = OpenCC("s2tw"), OpenCC("t2s")          # s2tw：台灣用字（麵、裡）

    def to_traditional(text: str) -> str:
        return _s2t.convert(text) if text else text

    def to_simplified(text: str) -> str:
        return _t2s.convert(text) if text else text


def _in_big5(char: str) -> bool:
    try:
        char.encode("cp950")
        return True
    except UnicodeEncodeError:
        return False


def ensure_traditional(text: str) -> str:
    """只把純簡體字（Big5 沒有的字）轉成繁體，本來就是繁體的字（例如「台」）不動。"""
    try:
        text.encode("cp950")
        return text
    except UnicodeEncodeError:
        return "".join(c if _in_big5(c) else to_traditional(c) for c in text)


_SENTENCE_END = re.compile(r"[。！？!?；;\n]+|\.(?=\s)")
_NOT_SPEAKABLE = re.compile(r"[*_#`>|~\[\]{}<>\\^=]+|[\U0001F000-\U0001FAFF☀-➿️]")


def split_sentences(buffer: str) -> tuple[list[str], str]:
    """把已收到的文字切成完整句子，回傳 (句子清單, 還沒講完的尾巴)。"""
    out, last = [], 0
    for m in _SENTENCE_END.finditer(buffer):
        s = buffer[last:m.end()].strip()
        if s:
            out.append(s)
        last = m.end()
    return out, buffer[last:]


def speakable(text: str) -> str:
    """去掉 Markdown 符號與表情符號，只留可以唸的字。"""
    return re.sub(r"\s+", " ", _NOT_SPEAKABLE.sub(" ", text)).strip()
