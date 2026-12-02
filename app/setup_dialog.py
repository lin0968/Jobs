"""下載模型：首次啟動（可選語言模型）或在設定頁換成還沒下載的本機模型時使用。"""
import time

from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

import config
from . import downloader
from .paths import MODELS
from .workers import DownloadWorker


def _size(n: int) -> str:
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


class SetupDialog(QDialog):
    def __init__(self, items, settings=None, parent=None):
        """settings 給了＝第一次使用：可以選本機模型（依有沒有顯示卡給建議）或雲端 API，選擇存進設定。"""
        super().__init__(parent)
        self.items = items
        self.settings = settings
        self.worker = None
        self.setWindowTitle(f"{config.APP_NAME}　{'首次設定' if settings is not None else '下載模型'}")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.model_box = None
        if settings is not None:
            from .engine import vulkan_devices
            gpus = vulkan_devices()
            recommended = "4b" if gpus else "2b"
            row = QHBoxLayout()
            row.addWidget(QLabel("語言模型"))
            self.model_box = QComboBox()
            for key in config.LOCAL_ORDER:
                m = config.MODELS[key]
                size = sum(f[2] for f in m["files"])
                tag = "（建議）" if key == recommended else ""
                self.model_box.addItem(f"{m['label']}　{_size(size)}{tag}", key)
            self.model_box.addItem("雲端 API（不下載語言模型，之後在設定頁填金鑰）", "api")
            self.model_box.setCurrentIndex(self.model_box.findData(recommended))
            self.model_box.currentIndexChanged.connect(self._refresh)
            row.addWidget(self.model_box, 1)
            lay.addLayout(row)
            hw = (f"偵測到顯示卡：{gpus[0]}。" if gpus else
                  "沒有偵測到可用的顯示卡，語言模型會只用 CPU 執行：建議 2B（0.8B 更快但比較笨）。")
            lay.addWidget(self._hint(hw + "之後可以在設定頁的「模型來源」更換。"))
        self.head = QLabel()
        lay.addWidget(self.head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        holder = QWidget()
        holder.setLayout(self.rows)
        lay.addWidget(holder)
        lay.addWidget(self._hint(f"下載位置：{MODELS}"))
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.status = self._hint("下載中斷後再開啟程式會從中斷處接續。")
        lay.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.go = QPushButton("開始下載")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        self.quit = QPushButton("離開" if settings is not None else "取消")
        self.quit.clicked.connect(self.reject)
        buttons.addWidget(self.go)
        buttons.addWidget(self.quit)
        lay.addLayout(buttons)
        self._refresh()

    @staticmethod
    def _hint(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("hint")
        label.setWordWrap(True)
        return label

    def _choice(self) -> str | None:
        return self.model_box.currentData() if self.model_box is not None else None

    def _refresh(self):
        choice = self._choice()
        if choice is not None:
            api = choice == "api"
            self.items = downloader.missing(None if api else choice, include_llm=not api)
        while self.rows.count():
            old = self.rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for i in self.items:
            row = QLabel(f"　•　{i.label}　{_size(i.size)}")
            row.setObjectName("info")
            self.rows.addWidget(row)
        total = sum(i.size for i in self.items)
        first = self.settings is not None
        if self.items:
            self.head.setText(f"{'第一次使用需要' if first else '需要'}下載開源模型，共 {_size(total)}：")
        else:
            self.head.setText("需要的模型都已經在電腦上了。")
        self.go.setText("開始下載" if self.items else "開始使用")
        self._fit()

    def start(self):
        if not self.items:
            self.accept()
            return
        if self.model_box is not None:
            self.model_box.setEnabled(False)
        self.go.setEnabled(False)
        self.quit.setText("取消")
        self.t0, self.b0 = time.monotonic(), None
        self.worker = DownloadWorker(self.items, self)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished_ok.connect(self.accept)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def accept(self):
        choice = self._choice()
        if choice is not None:       # 記下第一次選的模型（雲端 API 先設成 Claude，金鑰之後在設定頁填）
            self.settings["llm_source"] = "claude" if choice == "api" else "local"
            if choice != "api":
                self.settings["local_model"] = choice
        super().accept()

    def on_progress(self, done: int, total: int, label: str):
        if self.b0 is None:
            self.b0 = done      # 續傳時不把先前已下載的部分算進速度
        self.bar.setValue(int(1000 * done / total))
        secs = time.monotonic() - self.t0
        speed = (done - self.b0) / secs if secs > 1 else 0
        left = f"　剩餘約 {max(1, round((total - done) / speed / 60))} 分鐘" if speed > 0 else ""
        self.status.setText(f"{label}　{_size(done)} / {_size(total)}　{speed / 1e6:.1f} MB/s{left}")

    def on_failed(self, message: str):
        self.status.setText(message + "　已下載的部分會保留，可再按一次繼續。")
        self.go.setText("重試")
        self.go.setEnabled(True)
        if self.model_box is not None:
            self.model_box.setEnabled(True)
        self.quit.setText("離開" if self.settings is not None else "取消")
        self._fit()

    def _fit(self):
        """文字換行變多行時，視窗跟著長高（不然後面的字會被切掉）。"""
        lay = self.layout()
        lay.activate()
        need = lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else lay.sizeHint().height()
        if need > self.height():
            self.resize(self.width(), need)

    def reject(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancelled = True
            self.worker.wait(5000)
        super().reject()
