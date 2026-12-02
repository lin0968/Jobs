"""網頁伺服器（背景執行緒的 asyncio）⇄ Qt 主執行緒：Session 的東西都在 Qt 主執行緒處理。"""
import asyncio
import concurrent.futures

from PySide6.QtCore import QObject, Signal


class QtBridge(QObject):
    """把函式丟到 Qt 主執行緒執行；結果用 Future 拿回來（asyncio 那邊用 await run(fn)）。"""
    _call = Signal(object)

    def __init__(self):
        super().__init__()          # 在主執行緒建立：從別的執行緒發出的訊號會排進主執行緒的事件迴圈
        self._call.connect(self._run)

    def _run(self, job):
        fn, future = job
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(fn())
        except BaseException as e:      # 錯誤交回呼叫端處理
            future.set_exception(e)

    def submit(self, fn) -> concurrent.futures.Future:
        future = concurrent.futures.Future()
        self._call.emit((fn, future))
        return future

    async def run(self, fn, timeout: float = 30):
        return await asyncio.wait_for(asyncio.wrap_future(self.submit(fn)), timeout)
