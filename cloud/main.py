"""小賈維斯雲端版的進入點：python -m cloud.main --host 0.0.0.0 --port 8000

主執行緒跑 Qt 事件迴圈（每個帳號的 Session 都在這裡，視窗不顯示），網頁伺服器在背景執行緒。
引擎、模型、資料的位置用環境變數 LOCALCHAT_ENGINE／LOCALCHAT_MODELS／LOCALCHAT_DATA 指定（見 cloud/start.sh）。
"""
import argparse
import os
import signal
import sys


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="小賈維斯雲端多人版")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--parallel", type=int, default=8, help="語言模型同時處理幾段對話")
    p.add_argument("--whisper", type=int, default=2, help="語音辨識伺服器數量")
    p.add_argument("--tts", type=int, default=3, help="朗讀合成器數量")
    p.add_argument("--backend", default="auto", choices=["auto", "cuda", "vulkan", "cpu"])
    p.add_argument("--model", default=None, choices=["0.8b", "2b", "4b"])
    args = p.parse_args(argv)

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")      # 伺服器沒有螢幕：Session 的視窗都不顯示
    import config
    if args.model:
        config.MODEL = args.model
    config.BACKEND = args.backend

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication(["localchat-cloud"])
    app.setQuitOnLastWindowClosed(False)

    from app import downloader
    from app.paths import DATA, ROOT
    from .accounts import Accounts
    from .bridge import QtBridge
    from .engines import EngineHub
    from .server import WebServer
    from .session import Sessions

    missing = downloader.missing()
    if missing:
        print("缺少模型檔，請先執行 python -m cloud.fetch_models：" + "、".join(i.label for i in missing), file=sys.stderr)
        return 2

    hub = EngineHub(parallel=args.parallel, whisper=args.whisper, tts=args.tts, backend=args.backend)
    hub.start()
    bridge = QtBridge()
    accounts = Accounts(DATA / "accounts.db")
    sessions = Sessions(hub, DATA / "accounts", accounts)      # accounts：訪客的對話次數、清除過期的訪客帳號
    server = WebServer(args.host, args.port, accounts, sessions, bridge, hub, ROOT / "web")
    server.start()
    print(f"小賈維斯雲端版已啟動：http://{args.host}:{args.port}/（模型載入中，/healthz 可查狀態）", flush=True)

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    keepalive = QTimer()                # 讓 Python 有機會處理 Ctrl+C／SIGTERM
    keepalive.timeout.connect(lambda: None)
    keepalive.start(500)

    try:
        return app.exec()
    finally:
        sessions.close_all()
        server.stop()
        hub.stop()


if __name__ == "__main__":
    sys.exit(main())
