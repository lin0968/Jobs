"""音訊小工具（只用標準函式庫）。"""

from __future__ import annotations

import io
import math
import struct
import wave

MEDIA_TYPES = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "opus": "audio/ogg",
    "aac": "audio/aac",
    "flac": "audio/flac",
    "pcm": "audio/L16",
}


def sine_wav(duration: float = 0.3, frequency: float = 440.0, sample_rate: int = 22050, volume: float = 0.3) -> bytes:
    """產生單聲道 16-bit PCM 的正弦波 WAV（頭尾 10ms 淡入淡出避免爆音）。"""
    n = max(1, int(duration * sample_rate))
    fade = max(1, int(0.01 * sample_rate))
    frames = bytearray()
    for i in range(n):
        env = min(1.0, i / fade, (n - 1 - i) / fade) if n > 2 * fade else 1.0
        v = int(32767 * volume * env * math.sin(2 * math.pi * frequency * i / sample_rate))
        frames += struct.pack("<h", v)
    return pcm_to_wav(bytes(frames), sample_rate)


def pcm_to_wav(pcm: bytes, sample_rate: int, channels: int = 1, sample_width: int = 2) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sample_width)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


def wav_to_pcm(data: bytes) -> bytes:
    """取出 WAV 的 PCM 資料（給 response_format=pcm 用）。"""
    with wave.open(io.BytesIO(data), "rb") as w:
        return w.readframes(w.getnframes())
