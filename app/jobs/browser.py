"""用 Microsoft Edge 的獨立視窗（--app）或全螢幕（--kiosk）開啟 JOBS 介面。

用自己的設定檔資料夾（data\\edge），不會動到使用者平常的 Edge；沒有 Edge 時改用預設瀏覽器。
"""
import subprocess
import webbrowser
from pathlib import Path

EDGE_PATHS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]


def find_edge() -> str | None:
    import winreg           # Windows 才有；雲端版不會開 Edge
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                path = winreg.QueryValue(k, None)
                if path and Path(path).exists():
                    return path
        except OSError:
            pass
    return next((p for p in EDGE_PATHS if Path(p).exists()), None)


def open_ui(url: str, profile: Path, fullscreen: bool, size: tuple[int, int]):
    """開啟介面。用 Edge 開回傳它的程序（結束程式時用來關視窗）；改用預設瀏覽器回傳 None。"""
    edge = find_edge()
    if edge is None:
        webbrowser.open(url)
        return None
    profile.mkdir(parents=True, exist_ok=True)
    args = [edge, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--disable-sync",
            "--disable-features=Translate,msEdgeSidebarV2,msHubApps,msUndersideButton,msEdgeShopping",
            "--disable-background-mode", "--overscroll-history-navigation=0",
            "--autoplay-policy=no-user-gesture-required"]          # 說「播放…」時影片直接出聲，不用先點畫面
    if fullscreen:
        args += ["--kiosk", url, "--edge-kiosk-type=fullscreen"]
    else:
        args += [f"--app={url}", f"--window-size={size[0]},{size[1]}"]
    return subprocess.Popen(args, close_fds=True)
