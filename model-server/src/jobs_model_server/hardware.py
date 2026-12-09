"""硬體偵測與後端建議。只用標準函式庫（有 psutil 時優先使用）。

`python -m jobs_model_server detect` 會印出 `detect()` 的 JSON。
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
from typing import Any

GIB = 1024**3


def _run(cmd: list[str], timeout: float = 5.0) -> str | None:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def total_ram_bytes() -> int | None:
    try:
        import psutil  # type: ignore[import-untyped]

        return int(psutil.virtual_memory().total)
    except ImportError:
        pass
    system = platform.system()
    try:
        if system == "Windows":

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):  # type: ignore[attr-defined]
                return int(st.ullTotalPhys)
        elif system == "Linux":
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) * 1024
        elif system == "Darwin":
            out = _run(["sysctl", "-n", "hw.memsize"])
            if out:
                return int(out.strip())
    except (OSError, ValueError, AttributeError):
        pass
    if hasattr(os, "sysconf"):
        try:
            return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
        except (ValueError, OSError):
            pass
    return None


def nvidia_gpus() -> list[dict[str, Any]]:
    """以 nvidia-smi 查詢 NVIDIA GPU；沒有驅動或沒有 GPU 時回空清單。"""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    out = _run([exe, "--query-gpu=index,name,memory.total,driver_version", "--format=csv,noheader,nounits"])
    if not out:
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            vram_mib = int(float(parts[2]))
        except ValueError:
            vram_mib = 0
        gpus.append(
            {
                "index": int(parts[0]) if parts[0].isdigit() else parts[0],
                "name": parts[1],
                "vram_gb": round(vram_mib / 1024, 1),
                "driver": parts[3],
            }
        )
    return gpus


def apple_silicon() -> dict[str, Any] | None:
    if platform.system() != "Darwin" or platform.machine().lower() not in ("arm64", "aarch64"):
        return None
    brand = (_run(["sysctl", "-n", "machdep.cpu.brand_string"]) or "Apple Silicon").strip()
    return {"name": brand, "unified_memory": True}


def cpu_name() -> str:
    name = platform.processor()
    if platform.system() == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
                m = re.search(r"model name\s*:\s*(.+)", f.read())
                if m:
                    name = m.group(1).strip()
        except OSError:
            pass
    return name or platform.machine()


def engines_found() -> dict[str, Any]:
    """PATH 中可用的引擎執行檔與已安裝的 Python 套件。"""
    return {
        "llama-server": shutil.which("llama-server"),
        "ollama": shutil.which("ollama"),
        "vllm": shutil.which("vllm"),
        "piper": shutil.which("piper"),
        "whisper-server": shutil.which("whisper-server"),
        "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
    }


def recommend(hw: dict[str, Any]) -> dict[str, Any]:
    """依硬體給出建議的 profile 與各能力後端。純函式，方便測試。"""
    gpus = hw.get("gpus") or []
    ram = hw.get("ram_gb") or 0
    cpus = hw.get("cpu_count") or 0
    max_vram = max((g.get("vram_gb") or 0 for g in gpus), default=0)

    if max_vram >= 16:
        return {
            "profile": "local-vllm-cuda",
            "llm": "vllm（openai_compat）",
            "llm_model": "Qwen3.5-4B 以上（FP16/AWQ），VRAM 24GB+ 可考慮 8B～14B",
            "stt": "faster_whisper（cuda, float16, small～large-v3）",
            "tts": "piper 或 openai_compat",
            "reason": f"NVIDIA GPU VRAM {max_vram} GB ≥ 16 GB，適合 vLLM 高吞吐推論",
        }
    if max_vram >= 6:
        return {
            "profile": "local-llamacpp",
            "llm": "llama.cpp llama-server（CUDA，-ngl all）",
            "llm_model": "Qwen3.5-4B Q4_K_M GGUF",
            "stt": "faster_whisper（cuda, int8_float16, small）",
            "tts": "piper",
            "reason": f"NVIDIA GPU VRAM {max_vram} GB，llama.cpp 量化模型較省顯示記憶體",
        }
    if hw.get("apple_silicon") and ram >= 8:
        big = ram >= 16
        return {
            "profile": "local-llamacpp",
            "llm": "llama.cpp llama-server（Metal）或 Ollama",
            "llm_model": "Qwen3.5-4B Q4_K_M GGUF" if big else "Qwen3.5-2B Q4_K_M GGUF",
            "stt": "faster_whisper（cpu, int8, small）",
            "tts": "piper",
            "reason": f"Apple Silicon 統一記憶體 {ram} GB",
        }
    if ram >= 16 and cpus >= 8:
        return {
            "profile": "local-llamacpp",
            "llm": "llama.cpp llama-server（CPU / Vulkan）或 Ollama",
            "llm_model": "Qwen3.5-2B～4B Q4_K_M GGUF",
            "stt": "faster_whisper（cpu, int8, base～small）",
            "tts": "piper",
            "reason": f"無獨立大顯卡，但 RAM {ram} GB、{cpus} 執行緒足以跑小型量化模型",
        }
    return {
        "profile": "cloud-deepseek",
        "llm": "雲端 openai_compat（DeepSeek / OpenAI / RunPod）",
        "llm_model": "deepseek-chat 或 RunPod 上的 vLLM",
        "stt": "openai_compat（雲端）或 faster_whisper tiny（cpu, int8）",
        "tts": "piper（輕量，CPU 即可）或 openai_compat",
        "reason": f"硬體偏弱（RAM {ram} GB、{cpus} 執行緒、無可用 GPU），建議把 LLM 交給雲端",
        "alternatives": ["runpod"],
    }


def detect() -> dict[str, Any]:
    ram = total_ram_bytes()
    hw: dict[str, Any] = {
        "os": platform.system(),
        "os_release": platform.release(),
        "arch": platform.machine(),
        "python": sys.version.split()[0],
        "cpu": cpu_name(),
        "cpu_count": os.cpu_count(),
        "ram_gb": round(ram / GIB, 1) if ram else None,
        "gpus": nvidia_gpus(),
        "apple_silicon": apple_silicon(),
        "engines": engines_found(),
    }
    hw["recommendation"] = recommend(hw)
    return hw
