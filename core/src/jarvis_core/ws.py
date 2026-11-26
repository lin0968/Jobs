"""WebSocket 端點 /ws。

流程：客戶端連線 → 送 hello → core 回 welcome（含快照）→ 之後雙向收發事件。
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from jarvis_protocol import (
    PROTOCOL_VERSION,
    ErrorMessage,
    HelloMessage,
    PingMessage,
    PongMessage,
    TextInputMessage,
    TouchMessage,
    WelcomeMessage,
    parse_client_message,
)

from .hub import Client

log = logging.getLogger(__name__)
router = APIRouter()

HELLO_TIMEOUT_SECONDS = 10


async def _send_error(ws: WebSocket, code: str, message: str) -> None:
    await ws.send_text(ErrorMessage(code=code, message=message).model_dump_json())


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    app = ws.app
    hub = app.state.hub
    brain = app.state.brain

    await ws.accept()

    # 1. 等待 hello
    try:
        raw = await asyncio.wait_for(ws.receive_text(), timeout=HELLO_TIMEOUT_SECONDS)
        hello = parse_client_message(raw)
    except (asyncio.TimeoutError, ValidationError, WebSocketDisconnect):
        await _close_with_error(ws, "hello_required", "第一個訊息必須是 hello")
        return
    if not isinstance(hello, HelloMessage):
        await _close_with_error(ws, "hello_required", "第一個訊息必須是 hello")
        return
    if hello.protocol_version != PROTOCOL_VERSION:
        await _close_with_error(
            ws, "protocol_mismatch", f"協定版本不符：core={PROTOCOL_VERSION} client={hello.protocol_version}"
        )
        return

    client = Client(ws=ws, role=hello.role, device_name=hello.device_name)
    await ws.send_text(WelcomeMessage(client_id=client.id, snapshot=brain.state.snapshot).model_dump_json())
    hub.add(client)

    # 2. 事件迴圈
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = parse_client_message(raw)
            except ValidationError as e:
                await _send_error(ws, "invalid_message", str(e.errors()[:1]))
                continue

            if isinstance(msg, PingMessage):
                await ws.send_text(PongMessage(nonce=msg.nonce).model_dump_json())
            elif isinstance(msg, TextInputMessage):
                # 背景執行，避免阻塞此連線的收訊
                asyncio.create_task(brain.handle_text(msg))
            elif isinstance(msg, TouchMessage):
                await brain.handle_touch(msg)
            elif isinstance(msg, HelloMessage):
                await _send_error(ws, "duplicate_hello", "已完成 hello")
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(client.id)


async def _close_with_error(ws: WebSocket, code: str, message: str) -> None:
    try:
        await _send_error(ws, code, message)
        await ws.close(code=1008)
    except Exception:
        pass
