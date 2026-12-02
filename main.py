"""進入點：缺模型就先下載，然後開主視窗。"""
import sys

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication, QMessageBox

import config
from app import downloader
from app.paths import DATA, ENGINE
from app.style import STYLE


def _check_icon() -> str:
    """畫一個勾勾給核取方塊用（QSS 只能吃圖檔）。"""
    path = DATA / "check.png"
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#1c1c1c"), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline([QPointF(7, 17), QPointF(13.5, 23), QPointF(25, 10)])
    p.end()
    img.save(str(path))
    return path.as_posix()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setStyleSheet(STYLE.replace("__CHECK__", _check_icon()))
    if "--uninstall" in sys.argv:          # Windows「應用程式」裡按「解除安裝」
        from app.uninstall import run
        return run()

    lost = [n for n in ("llama-vulkan", "llama-cpu", "whisper") if not (ENGINE / n).is_dir()]
    if lost:
        QMessageBox.critical(None, config.APP_NAME, f"找不到 engine 資料夾中的 {'、'.join(lost)}，請重新解壓縮完整的程式資料夾。")
        return 1

    from app.store import Settings
    settings = Settings()
    local = settings["llm_source"] == "local"          # 用雲端 API 時不需要本機語言模型
    items = downloader.missing(settings["local_model"], include_llm=local)
    if items:
        from app.setup_dialog import SetupDialog
        first = local and not downloader.llm_present(settings["local_model"])     # 還沒有語言模型：讓使用者選
        if not SetupDialog(items, settings if first else None).exec():      # 取消或關閉視窗
            return 0

    if "--classic" in sys.argv or Settings()["ui"] == "classic":
        from app.window import MainWindow
        window = MainWindow()
        window.show()
    else:                                   # Ssun JOBS 網頁介面（設定視窗平常隱藏）
        from app.jobs.host import JobsWindow
        window = JobsWindow()
        window.start_ui()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
