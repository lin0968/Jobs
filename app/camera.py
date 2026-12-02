"""攝影機：預覽畫面，並可把目前畫面轉成 JPEG 送給模型。"""
import base64

from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QVideoSink


class Camera(QObject):
    frame = Signal(QImage)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cam = None
        self.latest = None
        self.session = QMediaCaptureSession(self)
        self.sink = QVideoSink(self)
        self.session.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._frame)

    @property
    def active(self) -> bool:
        return self.cam is not None

    def start(self, device):
        self.stop()
        self.cam = QCamera(device, self)
        self.cam.errorOccurred.connect(lambda _e, msg: self.error.emit(msg))
        self.session.setCamera(self.cam)
        self.cam.start()

    def stop(self):
        if self.cam is not None:
            self.cam.stop()
            self.session.setCamera(None)
            self.cam.deleteLater()
            self.cam = None
        self.latest = None

    def _frame(self, frame):
        img = frame.toImage()
        if not img.isNull():
            self.latest = img
            self.frame.emit(img)

    def data_url(self, max_side: int = 768) -> str | None:
        """目前畫面的 JPEG（data URL），沒有畫面就回 None。"""
        if self.latest is None:
            return None
        img = self.latest
        if max(img.width(), img.height()) > max_side:
            img = img.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "JPG", 85)
        return "data:image/jpeg;base64," + base64.b64encode(buf.data().data()).decode()
