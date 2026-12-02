"""安裝與移除共用的小工具（安裝程式 installer/setup.py 與 LocalChat.exe --uninstall 都會用）。只用標準函式庫。

安裝在使用者自己的資料夾（預設 %LOCALAPPDATA%\\Programs\\LocalChat），不需要系統管理員權限；
登錄檔也只寫目前使用者的「解除安裝」清單（HKCU），所以會出現在 Windows 的「應用程式」裡。
"""
import base64
import ctypes
import json
import os
import subprocess
import winreg
from ctypes import wintypes
from pathlib import Path

APP_NAME = "小賈維斯"
EXE = "LocalChat.exe"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LocalChat"
MANIFEST = "install.json"          # 安裝了哪些項目，移除時照著刪
KEEP = ("models", "data")          # 更新或移除程式時預設保留的資料夾
NO_WINDOW = 0x08000000             # CREATE_NO_WINDOW


def default_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / "LocalChat"


def known_folder(csidl: int) -> Path:
    """桌面（0x10）、開始功能表的「程式集」（0x02）等系統資料夾（桌面可能被 OneDrive 搬走，不能自己拼路徑）。"""
    buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    return Path(buf.value)


def shortcut_paths() -> dict:
    return {"desktop": known_folder(0x10) / f"{APP_NAME}.lnk", "start": known_folder(0x02) / f"{APP_NAME}.lnk"}


def powershell(script: str, wait: bool = True):
    """執行一段 PowerShell。用 -EncodedCommand（UTF-16）傳，路徑有中文或空白也不會出錯。

    wait=False：在背景執行，本程式結束後它會繼續跑（移除程式用它在自己結束後刪掉程式檔案）。
    注意不能加 DETACHED_PROCESS：PowerShell 沒有主控台會直接結束、什麼都沒做（實測）。
    """
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-EncodedCommand", encoded]
    if not wait:
        flags = NO_WINDOW | 0x00000200                                  # CREATE_NEW_PROCESS_GROUP
        for extra in (0x01000000, 0):                                   # 先試著脫離 Job，免得跟著本程式一起被結束
            try:
                return subprocess.Popen(args, creationflags=flags | extra, close_fds=True,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, cwd=os.environ.get("TEMP"))
            except OSError:
                continue
        return None
    return subprocess.run(args, creationflags=NO_WINDOW, capture_output=True, timeout=60)


def _quote(path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def make_shortcut(link: Path, target: Path, description: str):
    link.parent.mkdir(parents=True, exist_ok=True)
    powershell(
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _quote(link) + ");"
        f"$s.TargetPath = {_quote(target)}; $s.WorkingDirectory = {_quote(target.parent)};"
        f"$s.IconLocation = {_quote(str(target) + ',0')}; $s.Description = {_quote(description)}; $s.Save()")


def register(folder: Path, version: str, size_bytes: int):
    exe = folder / EXE
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
        for name, value in (("DisplayName", APP_NAME), ("DisplayVersion", version), ("Publisher", APP_NAME),
                            ("InstallLocation", str(folder)), ("DisplayIcon", f"{exe},0"),
                            ("UninstallString", f'"{exe}" --uninstall')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        for name, value in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", size_bytes // 1024)):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


def registered_dir() -> Path | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
            return Path(winreg.QueryValueEx(k, "InstallLocation")[0])
    except OSError:
        return None


def unregister(folder: Path):
    """只刪指向這個資料夾的登記，免得移除另一份安裝時把正在用的那份也弄掉。"""
    where = registered_dir()
    if where is not None and os.path.normcase(str(where)) == os.path.normcase(str(folder)):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_KEY)
        except OSError:
            pass


def read_manifest(folder: Path) -> dict:
    try:
        return json.loads((folder / MANIFEST).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def write_manifest(folder: Path, data: dict):
    (folder / MANIFEST).write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


def in_use(folder: Path) -> bool:
    """這個資料夾的程式是否正在執行（執行中的 exe 無法用寫入模式開啟）。"""
    exe = folder / EXE
    if not exe.exists():
        return False
    try:
        with open(exe, "r+b"):
            return False
    except PermissionError:
        return True
    except OSError:
        return False
