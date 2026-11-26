"""對話與事件協調：把客戶端事件轉為狀態變化。"""

from __future__ import annotations

import asyncio
import logging

from jarvis_protocol import (
    Emotion,
    RobotState,
    TextInputMessage,
    TouchGesture,
    TouchMessage,
)

from .model_client import ModelClient
from .state import StateManager

log = logging.getLogger(__name__)


class Brain:
    def __init__(self, state: StateManager, model: ModelClient, speak_seconds: float = 2.0) -> None:
        self.state = state
        self.model = model
        self.speak_seconds = speak_seconds
        self._busy = asyncio.Lock()

    async def handle_text(self, msg: TextInputMessage) -> None:
        if self._busy.locked():
            log.info("brain busy, ignoring text input")
            return
        async with self._busy:
            await self.state.update(state=RobotState.thinking, emotion=Emotion.thinking, caption="")
            try:
                reply = await self.model.chat(msg.text)
            except Exception:
                log.exception("model chat failed")
                await self.state.update(state=RobotState.error, emotion=Emotion.confused, caption="出了點問題")
                return
            # TODO: 接上 TTS 後，speaking 的長度應由實際語音長度決定
            await self.state.update(state=RobotState.speaking, emotion=Emotion.happy, caption=reply)
            await asyncio.sleep(self.speak_seconds)
            await self.state.update(state=RobotState.idle, emotion=Emotion.neutral)

    async def handle_touch(self, msg: TouchMessage) -> None:
        snap = self.state.snapshot
        # 範例行為：休眠中點兩下喚醒；待機中長按進入休眠
        if snap.state == RobotState.sleeping and msg.gesture == TouchGesture.double_tap:
            await self.state.update(state=RobotState.idle, emotion=Emotion.happy, caption="")
        elif snap.state == RobotState.idle and msg.gesture == TouchGesture.long_press:
            await self.state.update(state=RobotState.sleeping, emotion=Emotion.sleepy, caption="")
