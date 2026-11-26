"""硬體驅動介面。選定硬體後新增實作（例如透過序列埠與 ESP32 溝通的 SerialDriver）。"""

from __future__ import annotations

import logging
from typing import Protocol

from jarvis_protocol import HardwareCommand

log = logging.getLogger(__name__)


class Driver(Protocol):
    name: str

    async def execute(self, command: HardwareCommand) -> None: ...

    async def close(self) -> None: ...


class MockDriver:
    """不接任何硬體，只記錄收到的指令（開發與測試用）。"""

    name = "mock"

    def __init__(self) -> None:
        self.history: list[HardwareCommand] = []

    async def execute(self, command: HardwareCommand) -> None:
        log.info("mock execute: %s", command.model_dump_json())
        self.history.append(command)

    async def close(self) -> None:
        pass


DRIVERS = {"mock": MockDriver}


def make_driver(name: str) -> Driver:
    if name not in DRIVERS:
        raise ValueError(f"未知的硬體驅動：{name}（可用：{', '.join(DRIVERS)}）")
    return DRIVERS[name]()
