"""瀏覽器的麥克風、喇叭、相機。介面和桌面版的 MicStream／Player／Camera／Recorder 一樣，
所以沿用的 JobsWindow 流程不用改：聲音經 WebSocket 進出（格式見 PROTOCOL.md）。"""
import base64
import struct
import threading
import time

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from app.audio import RATE


class PseudoDevice:
    """放進桌面版「裝置」下拉選單的項目（桌面版放的是 QAudioDevice，流程只用到 description()）。"""

    def __init__(self, name: str):
        self._name = name

    def description(self) -> str:
        return self._name


BROWSER_MIC = PseudoDevice("瀏覽器的麥克風")
BROWSER_SPEAKER = PseudoDevice("瀏覽器的喇叭")
BROWSER_CAMERA = PseudoDevice("瀏覽器的相機")


class NetMic(QObject):
    """音訊分頁送來的 16 kHz 聲音（0x01 訊息）→ samples 訊號（接到喚醒詞偵測）。"""
    samples = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.connected = False      # 有分頁正在送麥克風聲音
        self._on = False
        self.device_name = ""

    @property
    def active(self) -> bool:
        return self._on and self.connected

    def start(self, device) -> bool:
        if not self.connected:
            return False
        self._on = True
        self.device_name = device.description()
        return True

    def stop(self):
        self._on = False
        self.device_name = ""

    def feed(self, pcm: bytes):
        """網頁伺服器的執行緒呼叫：Int16 小端序 → float32。"""
        if self._on and self.connected and len(pcm) >= 2:
            x = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
            self.samples.emit(x)


class NetRecorder(QObject):
    """桌面版「按住說話」的錄音器；網頁版改用點畫面上的球（同喚醒後聽指令），這個不會用到。"""
    level = Signal(float)

    def start(self, device) -> bool:
        return False

    def stop(self) -> np.ndarray:
        return np.zeros(0, dtype=np.float32)


class NetPlayer(QObject):
    """朗讀與提示音送到音訊分頁播放；分頁回報「開始播放第幾段」「播完了」時發出 started／idle（字幕、跟續對話用）。
    沒有音訊分頁時（例如只用打字）照聲音長度假裝播放，流程一樣會往下走。"""
    idle = Signal()
    started = Signal(object)

    SLACK = 6.0     # 分頁沒回報播完（關掉了、斷線）時，最多多等幾秒就當作播完

    def __init__(self, channel, parent=None):
        super().__init__(parent)
        self.channel = channel
        self.gain = 1.0
        self.device = None
        self._seq = 0
        self._tags = {}
        self._playing = False
        self._deadline = 0.0          # 依聲音長度估計：最晚這個時間應該播完
        self._virtual = False         # 沒有音訊分頁：用計時器假裝播放
        self._gen = 0
        self.watchdog = QTimer(self)
        self.watchdog.timeout.connect(self._check)
        self.watchdog.start(1000)

    @property
    def playing(self) -> bool:
        return self._playing

    def set_device(self, device):
        self.device = device

    def play(self, mono: np.ndarray, rate: int, tag=None):
        self._seq += 1
        sid = self._seq
        seconds = len(mono) / max(1, rate)
        now = time.monotonic()
        start_at = max(now, self._deadline) if self._playing else now
        self._deadline = start_at + seconds
        self._playing = True
        if not self.channel.has_owner:
            self._virtual = True
            gen = self._gen
            QTimer.singleShot(int((start_at - now) * 1000), lambda: self._virtual_start(gen, tag))
            QTimer.singleShot(int((self._deadline - now) * 1000) + 50, lambda: self._virtual_end(gen, sid))
            return
        self._virtual = False
        self._tags[sid] = tag
        pcm = (np.clip(mono * self.gain, -1, 1) * 32767).astype("<i2").tobytes()
        self.channel.send_binary(b"\x10" + struct.pack("<II", sid, int(rate)) + pcm, to="owner")

    def stop(self):
        """立刻停止並清空（不發出 idle，和桌面版一樣）。"""
        self._gen += 1
        self._tags.clear()
        if self._playing and not self._virtual:
            self.channel.send_json({"t": "stop_audio"}, to="owner")
        self._playing = False
        self._deadline = 0.0

    # ── 音訊分頁的回報（Session 在 Qt 主執行緒呼叫）────────────────────
    def on_played(self, sid: int):
        if sid in self._tags:
            for old in [k for k in self._tags if k < sid]:
                self._tags.pop(old, None)
            self.started.emit(self._tags.pop(sid))

    def on_idle(self, last: int):
        if self._playing and not self._virtual and last >= self._seq:
            self._finish()

    def owner_gone(self):
        """音訊分頁關掉或換人了：正在播的當作播完。"""
        if self._playing:
            self._gen += 1
            self._finish()

    # ── 內部 ────────────────────────────────────────────────────────
    def _finish(self):
        self._playing = False
        self._tags.clear()
        self._deadline = 0.0
        self.idle.emit()

    def _virtual_start(self, gen, tag):
        if gen == self._gen:
            self.started.emit(tag)

    def _virtual_end(self, gen, sid):
        if gen == self._gen and self._playing and sid == self._seq:
            self._finish()

    def _check(self):
        if self._playing and not self._virtual and time.monotonic() > self._deadline + self.SLACK:
            self._finish()


class NetCamera(QObject):
    """瀏覽器的相機：開關指令送給音訊分頁，分頁定期送 JPEG（0x02 訊息）；data_url() 給模型看最新一張。"""
    frame = Signal(object)          # 桌面版用來顯示預覽；網頁版不發出
    error = Signal(str)

    MAX_AGE = 30.0                  # 太舊的畫面不給模型

    def __init__(self, channel, parent=None):
        super().__init__(parent)
        self.channel = channel
        self._on = False
        self._jpeg = None
        self._at = 0.0
        self._lock = threading.Lock()

    @property
    def active(self) -> bool:
        return self._on

    def start(self, device=None):
        self._on = True
        self.channel.send_json({"t": "camera", "op": "start"}, to="owner")

    def stop(self):
        if self._on:
            self.channel.send_json({"t": "camera", "op": "stop"}, to="owner")
        self._on = False
        with self._lock:
            self._jpeg = None

    def snap(self):
        if self._on:
            self.channel.send_json({"t": "camera", "op": "snap"}, to="owner")

    def client_state(self, on: bool):
        self._on = bool(on)
        if not on:
            with self._lock:
                self._jpeg = None

    def set_frame(self, jpeg: bytes):
        """網頁伺服器的執行緒呼叫。"""
        if self._on and jpeg[:2] == b"\xff\xd8":
            with self._lock:
                self._jpeg, self._at = jpeg, time.monotonic()

    def data_url(self, max_side: int = 768) -> str | None:
        with self._lock:
            if self._jpeg is None or time.monotonic() - self._at > self.MAX_AGE:
                return None
            return "data:image/jpeg;base64," + base64.b64encode(self._jpeg).decode("ascii")
