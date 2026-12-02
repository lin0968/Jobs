"""錄音（按住說話）與播放（朗讀），都走 QtMultimedia。"""
import io
import wave
from collections import deque

import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, QObject, QTimer, Signal
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QAudioSource

RATE = 16000  # whisper 要的取樣率

_DTYPES = {
    QAudioFormat.SampleFormat.UInt8: (np.uint8, lambda a: (a.astype(np.float32) - 128) / 128),
    QAudioFormat.SampleFormat.Int16: (np.int16, lambda a: a.astype(np.float32) / 32768),
    QAudioFormat.SampleFormat.Int32: (np.int32, lambda a: a.astype(np.float32) / 2147483648),
    QAudioFormat.SampleFormat.Float: (np.float32, lambda a: a),
}


def _format(rate: int, channels: int = 1, sample=QAudioFormat.SampleFormat.Int16) -> QAudioFormat:
    f = QAudioFormat()
    f.setSampleRate(rate)
    f.setChannelCount(channels)
    f.setSampleFormat(sample)
    return f


def _resample(mono: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or len(mono) == 0:
        return mono
    if src % dst == 0:                      # 整數倍降頻：先平均再取樣，避免混疊
        k = src // dst
        n = len(mono) // k * k
        return mono[:n].reshape(-1, k).mean(axis=1)
    x = np.linspace(0, len(mono) - 1, int(len(mono) * dst / src))
    return np.interp(x, np.arange(len(mono)), mono).astype(np.float32)


def to_wav(mono: np.ndarray, rate: int = RATE) -> bytes:
    """float32 單聲道 → 16-bit WAV 位元組。"""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(mono, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


class Recorder(QObject):
    """start() 開始錄，stop() 回傳 16kHz 單聲道 float32 陣列。"""
    level = Signal(float)     # 錄音中每收到一小段聲音，發出它的音量（RMS，0~1）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = None
        self.chunks = []

    def start(self, device) -> bool:
        self.stop()
        fmt = _format(RATE)
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
        if fmt.sampleFormat() not in _DTYPES:
            return False
        self.fmt = fmt
        self.chunks = []
        self.source = QAudioSource(device, fmt, self)
        self.io = self.source.start()
        if self.io is None:
            self.source = None
            return False
        self.io.readyRead.connect(self._read)
        return True

    def _read(self):
        data = self.io.readAll().data()
        if data:
            self.chunks.append(data)
            dtype, norm = _DTYPES[self.fmt.sampleFormat()]
            size = np.dtype(dtype).itemsize
            samples = norm(np.frombuffer(data[:len(data) // size * size], dtype=dtype))
            if len(samples):
                self.level.emit(float(np.sqrt(np.mean(samples * samples))))

    def stop(self) -> np.ndarray:
        if self.source is None:
            return np.zeros(0, np.float32)
        self._read()
        self.source.stop()
        self.source.deleteLater()
        self.source = None
        dtype, norm = _DTYPES[self.fmt.sampleFormat()]
        raw = b"".join(self.chunks)
        ch = self.fmt.channelCount()
        frame = np.dtype(dtype).itemsize * ch
        a = norm(np.frombuffer(raw[:len(raw) // frame * frame], dtype=dtype)).reshape(-1, ch).mean(axis=1)
        return _resample(a, self.fmt.sampleRate(), RATE).astype(np.float32)


class _Resampler:
    """串流用的降頻：每段聲音接著上一段算，段與段之間不會出現接縫。"""

    def __init__(self, src: int, dst: int):
        self.step = src / dst
        self.buf = np.zeros(0, np.float32)
        self.pos = 0.0

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.step == 1:
            return x
        buf = np.concatenate([self.buf, x])
        if self.step.is_integer():           # 48k → 16k 這類整數倍：平均後取樣
            k = int(self.step)
            n = len(buf) // k * k
            self.buf = buf[n:]
            return buf[:n].reshape(-1, k).mean(axis=1).astype(np.float32)
        if len(buf) < 2:
            self.buf = buf
            return np.zeros(0, np.float32)
        count = int((len(buf) - 1 - self.pos) // self.step) + 1
        idx = self.pos + np.arange(count) * self.step
        out = np.interp(idx, np.arange(len(buf)), buf).astype(np.float32)
        keep = int(idx[-1])
        self.pos = idx[-1] + self.step - keep
        self.buf = buf[keep:]
        return out


class MicStream(QObject):
    """持續收音（喚醒詞用）：約每 0.1 秒發出一段 16kHz 單聲道 float32 陣列。"""
    samples = Signal(object)
    CHUNK = RATE // 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = None
        self.device_name = ""

    @property
    def active(self) -> bool:
        return self.source is not None

    def start(self, device) -> bool:
        self.stop()
        fmt = _format(RATE)
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
        if fmt.sampleFormat() not in _DTYPES:
            return False
        self.fmt = fmt
        self.dtype, self.norm = _DTYPES[fmt.sampleFormat()]
        self.frame = np.dtype(self.dtype).itemsize * fmt.channelCount()
        self.rest = b""
        self.pending, self.pending_len = [], 0
        self.resample = _Resampler(fmt.sampleRate(), RATE)
        self.source = QAudioSource(device, fmt, self)
        self.source.setBufferSize(fmt.bytesForDuration(200_000))
        self.io = self.source.start()
        if self.io is None:
            self.source = None
            return False
        self.io.readyRead.connect(self._read)
        self.device_name = device.description()
        return True

    def _read(self):
        data = self.rest + self.io.readAll().data()
        n = len(data) // self.frame * self.frame
        self.rest = data[n:]
        if n:
            ch = self.fmt.channelCount()
            mono = self.norm(np.frombuffer(data[:n], dtype=self.dtype)).reshape(-1, ch).mean(axis=1)
            out = self.resample(mono.astype(np.float32))
            self.pending.append(out)
            self.pending_len += len(out)
            if self.pending_len >= self.CHUNK:     # 麥克風每 10 毫秒就來一小段，湊滿 0.1 秒再送出
                self.samples.emit(np.concatenate(self.pending))
                self.pending, self.pending_len = [], 0

    def stop(self):
        if self.source is not None:
            self.source.stop()
            self.source.deleteLater()
            self.source = None
            self.device_name = ""


class Player(QObject):
    """依序播放多段聲音。每段開始播時發出 started(tag)，全部播完時發出 idle。"""
    idle = Signal()
    started = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.device = None
        self.queue = deque()
        self.sink = None
        self.buffer = None
        self.gain = 1.0          # 程式自己的音量（0～1.5）

    def set_device(self, device):
        self.stop()
        self.device = device
        self.sink = None

    @property
    def playing(self) -> bool:
        return self.buffer is not None

    def play(self, mono: np.ndarray, rate: int, tag=None):
        """排入一段 float32 單聲道聲音。tag 會在這段開始播時隨 started 發出（例如這句話的文字）。"""
        self.queue.append((mono, rate, tag))
        if not self.playing:
            self._next()

    def _next(self):
        if self.device is None or not self.queue:
            self.buffer = None
            return
        mono, rate, tag = self.queue.popleft()
        if self.gain != 1.0:
            mono = mono * self.gain
        fmt = _format(rate)
        if not self.device.isFormatSupported(fmt):   # 裝置不收這個格式：轉成它偏好的
            pref = self.device.preferredFormat()
            mono = _resample(mono, rate, pref.sampleRate())
            fmt = _format(pref.sampleRate(), pref.channelCount())
        pcm = (np.clip(mono, -1, 1) * 32767).astype("<i2")
        if fmt.channelCount() > 1:
            pcm = np.repeat(pcm[:, None], fmt.channelCount(), axis=1)
        if self.sink is None or self.sink.format() != fmt:
            if self.sink is not None:
                self.sink.deleteLater()
            self.sink = QAudioSink(self.device, fmt, self)
            self.sink.stateChanged.connect(self._state)
        self.buffer = QBuffer(self)
        self.buffer.setData(pcm.tobytes())
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.sink.start(self.buffer)
        self.started.emit(tag)

    def _state(self, state):
        if state == QAudio.State.IdleState and self.buffer is not None:   # 這一段播完了
            QTimer.singleShot(0, self._finished)

    def _finished(self):
        if self.buffer is None:
            return
        self.sink.stop()
        self.buffer.deleteLater()
        self.buffer = None
        if self.queue:
            self._next()
        else:
            self.idle.emit()

    def stop(self):
        self.queue.clear()
        if self.buffer is not None:
            self.buffer.deleteLater()
            self.buffer = None
            self.sink.stop()
