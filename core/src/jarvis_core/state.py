"""機器人全域狀態管理。"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from jarvis_protocol import Emotion, RobotSnapshot, RobotState

Listener = Callable[[RobotSnapshot], Awaitable[None]]


class StateManager:
    """持有目前的 RobotSnapshot；每次變更遞增 revision 並通知所有監聽者。"""

    def __init__(self) -> None:
        self._snapshot = RobotSnapshot()
        self._lock = asyncio.Lock()
        self._listeners: list[Listener] = []

    @property
    def snapshot(self) -> RobotSnapshot:
        return self._snapshot

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    async def update(
        self,
        *,
        state: RobotState | None = None,
        emotion: Emotion | None = None,
        caption: str | None = None,
    ) -> RobotSnapshot:
        async with self._lock:
            current = self._snapshot
            self._snapshot = RobotSnapshot(
                revision=current.revision + 1,
                state=state if state is not None else current.state,
                emotion=emotion if emotion is not None else current.emotion,
                caption=caption if caption is not None else current.caption,
                updated_at=datetime.now(timezone.utc),
            )
            snap = self._snapshot
        for listener in list(self._listeners):
            await listener(snap)
        return snap
