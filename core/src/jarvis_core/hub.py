"""WebSocket 連線管理與廣播。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field

from fastapi import WebSocket

from jarvis_protocol import ClientRole, RobotSnapshot, StateMessage

log = logging.getLogger(__name__)


@dataclass
class Client:
    ws: WebSocket
    role: ClientRole
    device_name: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])


class ConnectionHub:
    def __init__(self) -> None:
        self._clients: dict[str, Client] = {}

    @property
    def clients(self) -> list[Client]:
        return list(self._clients.values())

    def add(self, client: Client) -> None:
        self._clients[client.id] = client
        log.info("client connected: %s (%s)", client.id, client.role.value)

    def remove(self, client_id: str) -> None:
        if self._clients.pop(client_id, None):
            log.info("client disconnected: %s", client_id)

    async def broadcast_state(self, snapshot: RobotSnapshot) -> None:
        payload = StateMessage(snapshot=snapshot).model_dump_json()
        clients = self.clients
        results = await asyncio.gather(
            *(c.ws.send_text(payload) for c in clients), return_exceptions=True
        )
        for client, result in zip(clients, results):
            if isinstance(result, Exception):
                log.warning("send to %s failed: %s", client.id, result)
                self.remove(client.id)
