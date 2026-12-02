"""錄製聲紋：請使用者說幾次喚醒詞，每次都算一份聲紋，最後取平均存起來。"""
import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from .wake import consistency

NEEDED = 3                  # 要錄幾次
MIN_CONSISTENCY = 0.45      # 幾次之間最不像的一對低於這個值，代表混到別的聲音，要重錄
HINT_AFTER = 8              # 幾秒沒聽到喚醒詞就提示


class EnrollDialog(QDialog):
    def __init__(self, worker, phrase: str, parent=None, who: str = ""):
        super().__init__(parent)
        self.worker, self.phrase = worker, phrase
        self.samples = []
        self.last = time.monotonic()
        self.setWindowTitle(f"錄製聲紋：{who}" if who else "錄製聲紋")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        intro = QLabel(f"請在安靜的地方，用平常說話的音量對麥克風說「{phrase}」。\n"
                       f"每說一次停一下，總共 {NEEDED} 次。")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        self.dots = QLabel()
        self.dots.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dots.setStyleSheet("font-size: 26px; letter-spacing: 10px;")
        lay.addWidget(self.dots)
        self.meter = QProgressBar()
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(10)
        lay.addWidget(self.meter)
        self.status = QLabel()
        self.status.setObjectName("hint")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        note = QLabel("聲紋只存成一組數字（不含錄音），放在 data\\profiles.json，不會上傳。")
        note.setObjectName("hint")
        note.setWordWrap(True)
        lay.addWidget(note)

        buttons = QHBoxLayout()
        self.redo = QPushButton("重錄")
        self.redo.clicked.connect(self._restart)
        buttons.addWidget(self.redo)
        buttons.addStretch(1)
        self.save = QPushButton("儲存")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(self.save)
        buttons.addWidget(cancel)
        lay.addLayout(buttons)

        worker.enrolled.connect(self._on_sample)
        worker.level.connect(self._on_level)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._check_idle)
        self.timer.start(1000)
        self._restart()

    def _restart(self):
        self.samples = []
        self.last = time.monotonic()
        self._show(f"請說「{self.phrase}」。")

    def _show(self, message: str):
        n = len(self.samples)
        self.dots.setText("●" * n + "○" * (NEEDED - n))
        self.status.setText(message)
        self.save.setEnabled(n >= NEEDED and consistency(self.samples) >= MIN_CONSISTENCY)

    def _on_sample(self, embedding):
        if len(self.samples) >= NEEDED:
            return
        self.samples.append(embedding)
        self.last = time.monotonic()
        left = NEEDED - len(self.samples)
        if left:
            self._show(f"聽到了！請再說一次（還要 {left} 次）。")
        elif consistency(self.samples) < MIN_CONSISTENCY:
            self._show("這幾次的聲音差異太大，可能錄到別人說話或雜音，請按「重錄」。")
        else:
            self._show("錄好了，按「儲存」完成。")

    def _on_level(self, rms: float):
        db = 20 * math.log10(max(rms, 1e-6))
        self.meter.setValue(int(min(100, max(0, (db + 55) / 43 * 100))))

    def _check_idle(self):
        if len(self.samples) < NEEDED and time.monotonic() - self.last > HINT_AFTER:
            self._show(f"還沒聽到「{self.phrase}」。請靠近麥克風、說清楚一點；"
                       "音量條不會動的話，請到「攝影機與裝置」換一支麥克風。")
            self.last = time.monotonic()

    def done(self, result: int):
        self.timer.stop()
        self.worker.enrolled.disconnect(self._on_sample)
        self.worker.level.disconnect(self._on_level)
        super().done(result)
