#!/usr/bin/env python3
"""system_info：跨平台（標準函式庫）取得作業系統、CPU、記憶體、開機時間、磁碟用量。

取不到的項目（例如某平台沒有 uptime）就略過，不會失敗。協定見 skills/SPEC.md §4。
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def read_params() -> dict:
    sys.stdin.buffer.read()  # 此工具沒有參數；仍讀完 stdin 以符合協定
    return {}


def _sysctl(name: str) -> str | None:
    try:
        out = subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=3)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def uptime_seconds() -> float | None:
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_uint64
            return ctypes.windll.kernel32.GetTickCount64() / 1000
        if os.path.exists("/proc/uptime"):  # Linux / Android
            with open("/proc/uptime", encoding="ascii") as f:
                return float(f.read().split()[0])
        boot = _sysctl("kern.boottime")  # macOS / BSD：「{ sec = 1700000000, usec = 0 } ...」
        if boot and "sec =" in boot:
            sec = int(boot.split("sec =")[1].split(",")[0])
            return time.time() - sec
    except Exception:  # noqa: BLE001 - 取不到就略過
        return None
    return None


def memory_total_bytes() -> int | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class MemoryStatusEx(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            stat = MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(stat)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return int(stat.ullTotalPhys)
            return None
        if os.path.exists("/proc/meminfo"):
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) * 1024
        value = _sysctl("hw.memsize")
        return int(value) if value and value.isdigit() else None
    except Exception:  # noqa: BLE001
        return None


def os_name() -> str:
    system = platform.system()
    if system == "Windows":
        version = platform.version()
        release = platform.release()
        try:  # 舊版 Python 會把 Windows 11（組建 ≥ 22000）回報成 10
            if release == "10" and int(version.split(".")[2]) >= 22000:
                release = "11"
        except (IndexError, ValueError):
            pass
        return f"Windows {release}（{version}）"
    if system == "Darwin":
        return f"macOS {platform.mac_ver()[0] or platform.release()}"
    if system == "Linux":
        try:
            info = platform.freedesktop_os_release()
            return info.get("PRETTY_NAME") or f"Linux {platform.release()}"
        except (OSError, AttributeError):
            return f"Linux {platform.release()}"
    return f"{system} {platform.release()}".strip()


def fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, rem = divmod(minutes, 24 * 60)
    hours, mins = divmod(rem, 60)
    parts = ([f"{days} 天"] if days else []) + ([f"{hours} 小時"] if hours or days else []) + [f"{mins} 分鐘"]
    return " ".join(parts)


def disk_root() -> str:
    if sys.platform == "win32":
        return (os.environ.get("SystemDrive") or "C:") + "\\"
    return "/"


def run() -> dict:
    items = [
        {"label": "作業系統", "value": os_name()},
        {"label": "架構", "value": platform.machine() or "未知"},
        {"label": "CPU 核心數", "value": str(os.cpu_count() or "未知")},
    ]
    mem = memory_total_bytes()
    if mem:
        items.append({"label": "記憶體", "value": fmt_bytes(mem)})
    up = uptime_seconds()
    if up is not None:
        items.append({"label": "已開機", "value": fmt_duration(up)})
    root = disk_root()
    try:
        usage = shutil.disk_usage(root)
        pct = usage.used / usage.total * 100 if usage.total else 0
        items.append({"label": f"磁碟 {root}",
                      "value": f"已用 {fmt_bytes(usage.used)} / {fmt_bytes(usage.total)}（{pct:.0f}%），"
                               f"剩餘 {fmt_bytes(usage.free)}"})
    except OSError:
        pass
    items.append({"label": "Python", "value": platform.python_version()})

    content = "\n".join(f"- {i['label']}：{i['value']}" for i in items)
    return {
        "content": f"這台電腦的系統資訊：\n{content}",
        "card": {"kind": "info", "title": "系統資訊", "body": os_name(), "items": items},
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        read_params()
        emit({"type": "result", "ok": True, **run()})
    except Exception as e:
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"無法取得系統資訊：{e}", "retryable": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
