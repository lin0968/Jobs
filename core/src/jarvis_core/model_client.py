"""與 model-server 溝通的介面。

目前只有 EchoModelClient 佔位實作；等 model-server 完成後，新增一個透過 HTTP
呼叫 model-server 的實作即可，Brain 不需修改。
"""

from __future__ import annotations

from typing import Protocol


class ModelClient(Protocol):
    async def chat(self, text: str) -> str:
        """輸入使用者文字，回傳機器人的回覆文字。"""
        ...


class EchoModelClient:
    """佔位用：原樣回覆，方便在沒有模型時測試整條流程。"""

    async def chat(self, text: str) -> str:
        return f"你說：{text}"
