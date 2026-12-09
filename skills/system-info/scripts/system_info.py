#!/usr/bin/env python3
"""system_info：跨平台（標準函式庫）取得作業系統、CPU（含即時使用率）、記憶體（含使用量）、開機時間、磁碟用量。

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


def memory_bytes() -> tuple[int, int | None] | None:
    """回傳（總量, 可用量）；可用量取不到時為 None。"""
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
                return int(stat.ullTotalPhys), int(stat.ullAvailPhys)
            return None
        if os.path.exists("/proc/meminfo"):
            info = {}
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    key, _, rest = line.partition(":")
                    if rest.split():
                        info[key] = int(rest.split()[0]) * 1024
            if "MemTotal" in info:
                return info["MemTotal"], info.get("MemAvailable")
            return None
        value = _sysctl("hw.memsize")
        if not (value and value.isdigit()):
            return None
        return int(value), _mac_available_bytes()
    except Exception:  # noqa: BLE001
        return None


def _mac_available_bytes() -> int | None:
    """macOS：可用 ≈ (free + inactive + speculative) 頁。"""
    try:
        out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=3).stdout
        page = int(out.split("page size of")[1].split()[0]) if "page size of" in out else 4096
        pages = {}
        for line in out.splitlines()[1:]:
            key, _, value = line.partition(":")
            value = value.strip().rstrip(".")
            if value.isdigit():
                pages[key.strip()] = int(value)
        return page * sum(pages.get(k, 0) for k in ("Pages free", "Pages inactive", "Pages speculative"))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _cpu_times() -> tuple[float, float] | None:
    """回傳（閒置, 總計）累計時間；取不到時 None。"""
    if sys.platform == "win32":
        import ctypes
        idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        return float(idle.value), float(kernel.value + user.value)  # kernel 已包含 idle
    if os.path.exists("/proc/stat"):
        with open("/proc/stat", encoding="ascii") as f:
            fields = [float(x) for x in f.readline().split()[1:]]
        idle = fields[3] + (fields[4] if len(fields) > 4 else 0)  # idle + iowait
        return idle, sum(fields)
    return None


def cpu_percent(interval: float = 0.5) -> float | None:
    """取樣 interval 秒的整體 CPU 使用率（%）。"""
    try:
        a = _cpu_times()
        if a is not None:
            time.sleep(interval)
            b = _cpu_times()
            if b is None or b[1] <= a[1]:
                return None
            return max(0.0, min(100.0, (1 - (b[0] - a[0]) / (b[1] - a[1])) * 100))
        if sys.platform == "darwin":  # macOS：top 第二次取樣才是即時值
            out = subprocess.run(["top", "-l", "2", "-n", "0", "-s", "1"], capture_output=True, text=True,
                                 timeout=5).stdout
            line = [ln for ln in out.splitlines() if ln.startswith("CPU usage")][-1]
            idle = float(line.split("%")[-2].split()[-1])
            return max(0.0, 100 - idle)
    except Exception:  # noqa: BLE001
        return None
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
    items = []
    cpu = cpu_percent()
    if cpu is not None:
        items.append({"label": "CPU 使用率", "value": f"{cpu:.0f}%"})
    mem = memory_bytes()
    if mem:
        total, avail = mem
        if avail is not None and total:
            used = total - avail
            items.append({"label": "記憶體使用",
                          "value": f"{fmt_bytes(used)} / {fmt_bytes(total)}（{used / total * 100:.0f}%）"})
        else:
            items.append({"label": "記憶體", "value": fmt_bytes(total)})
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
    items.append({"label": "CPU 核心數", "value": str(os.cpu_count() or "未知")})
    items.append({"label": "架構", "value": platform.machine() or "未知"})

    content = "\n".join(f"- {i['label']}：{i['value']}" for i in items)
    return {
        # 作業系統已在卡片 body；Python 版本只給模型參考，不放卡片
        "content": f"這台電腦的系統資訊（{os_name()}，Python {platform.python_version()}，本機時間 {time.strftime('%Y-%m-%d %H:%M')}）：\n{content}",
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
