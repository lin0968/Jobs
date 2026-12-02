"""播放 YouTube 音樂：呼叫 yt_music.py（tool.json 的 run.script），腳本本身不做任何修改。

腳本在另一個 Python 環境執行（需要 yt-dlp）：先用 run.python，找不到再試 py -3、python。
腳本會一直跑到歌曲播完；這裡讀它印出的「▶ 正在播放：…」就回報結果，讓它在背景繼續播。
暫停／繼續是把腳本底下的播放程序（yt-dlp、ffplay）暫時凍結，腳本不用支援。
"""
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

from app import proc

NO_WINDOW = subprocess.CREATE_NO_WINDOW
_lock = threading.RLock()
_proc = None            # 正在播放的腳本程序
_paused = None          # None／"wake"（喚醒時自動暫停）／"user"（使用者說暫停）
_python_cache = {}


def _script(settings) -> Path:
    path = Path(settings.get("script", "yt_music.py"))
    return path if path.is_absolute() else Path(__file__).parent / path


def _python(settings):
    """找一個裝了 yt-dlp 的 Python，回傳指令（例如 ["py", "-3"]）；找不到回傳 None。"""
    key = settings.get("python") or ""
    if key not in _python_cache:
        _python_cache[key] = None
        for cmd in ([[key]] if key else []) + [["py", "-3"], ["python"]]:
            try:
                r = subprocess.run(cmd + ["-c", "import yt_dlp"], capture_output=True, timeout=30,
                                   creationflags=NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if r.returncode == 0:
                _python_cache[key] = cmd
                break
    return _python_cache[key]


def available(settings):
    """可以用就回傳 None，否則回傳原因。"""
    if not _script(settings).exists():
        return f"找不到腳本 {_script(settings)}"
    if _python(settings) is None:
        return "找不到裝了 yt-dlp 的 Python（請執行 python -m pip install -U \"yt-dlp[default]\"）"
    return None


def playing() -> bool:
    return _proc is not None and _proc.poll() is None


def speech_hint() -> str:
    """音樂在播（或暫停中）時，使用者很可能說這些話：交給語音辨識當提示，短指令才不會聽錯。"""
    return "停止播放、暫停一下、繼續播放" if playing() else ""


def stop() -> bool:
    """停止播放。有在播放就回傳 True。"""
    global _proc, _paused
    with _lock:
        was = playing()
        proc.kill_tree(_proc)
        _proc, _paused = None, None
        return was


def pause(reason: str = "user") -> bool:
    """暫停。reason="wake" 是喚醒時自動暫停，之後 resume("wake") 會自動接著播。"""
    global _paused
    with _lock:
        if not playing():
            return False
        if _paused is None:
            proc.suspend(proc.descendants(_proc.pid), True)
        if _paused is None or reason == "user":
            _paused = reason
        return True


def resume(reason: str = "user") -> bool:
    """繼續播放。resume("wake") 只解除喚醒時的自動暫停，使用者自己說暫停的不會被接著播。"""
    global _paused
    with _lock:
        if not playing() or _paused is None or (reason == "wake" and _paused != "wake"):
            return False
        proc.suspend(proc.descendants(_proc.pid), False)
        _paused = None
        return True


def _drain(p, lines: queue.Queue):
    for line in p.stdout:
        lines.put(line)
    lines.put(None)                 # 腳本結束（歌播完、找不到或出錯）


def run(arguments: dict, settings: dict) -> str:
    global _proc
    mode = str(arguments.get("mode") or "").strip()
    query = str(arguments.get("query") or "").strip()
    if mode == "stop":
        return "已停止播放音樂。" if stop() else "目前沒有在播放音樂。"
    if mode == "pause":
        return "音樂已暫停，說「繼續播放」可以接著聽。" if pause("user") else "目前沒有在播放音樂。"
    if mode == "resume":
        return "已繼續播放音樂。" if resume("user") else "目前沒有暫停中的音樂。"
    if mode not in ("song", "artist") or not query:
        return "沒有說要播放哪首歌或哪位歌手。"
    python = _python(settings)
    if python is None:
        return "這台電腦沒有可以播放 YouTube 音樂的環境（需要 Python 與 yt-dlp）。"

    stop()                          # 一次只播一首
    # PYTHONUNBUFFERED：輸出接到管線時 Python 預設會整批暫存，不設的話要等歌播完才讀得到「正在播放」
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    script = _script(settings)
    p = subprocess.Popen(python + [str(script), mode, query], cwd=str(script.parent), env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    proc.adopt(p)                   # 本程式結束時音樂也跟著停
    lines = queue.Queue()
    threading.Thread(target=_drain, args=(p, lines), daemon=True).start()
    deadline = time.monotonic() + float(settings.get("timeout", 30))
    seen = []
    while True:
        try:
            line = lines.get(timeout=max(0.1, deadline - time.monotonic()))
        except queue.Empty:
            proc.kill_tree(p)
            return "搜尋 YouTube 逾時，可能是網路太慢或沒有網路。"
        if line is None:
            p.wait()
            detail = "；".join(seen[-3:]) or "腳本沒有輸出"
            return f"播放失敗：{detail}"
        line = line.strip()
        if line:
            seen.append(line)
        if "正在播放：" in line:
            with _lock:
                _proc = p
            return "正在播放：" + line.split("正在播放：", 1)[1]
        if "找不到結果" in line:
            proc.kill_tree(p)
            return f"在 YouTube 找不到「{query}」。"
