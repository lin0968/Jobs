"""智慧家電驅動介面。

每台設備在 devices.json 以 `driver` 欄位指定驅動。驅動只做兩件事：
- apply(device, desired) → DriverResult：把「期望狀態」送給設備，回報設備是否**真的確認**（acknowledged）。
- read(device) → dict | None：讀取設備目前狀態；None 表示未知（設備沒有回報）。

狀態 dict 的鍵：power (bool)、value (數字或 None)、mode (str 或 None)。

接上真實後端（Home Assistant REST、MQTT…）時：繼承 Driver、實作 apply/read，
在 DRIVERS 註冊名稱，然後把 devices.json 中設備的 `driver` 改成該名稱即可。
詳見 references/drivers.md。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime


class DriverError(Exception):
    """指令無法送出（連線失敗、後端拒絕…）。retryable 表示稍後重試可能成功。"""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass
class DriverResult:
    acknowledged: bool          # 設備是否回報成功；False → 卡片 confirmed=false（只能說「指令已送出」）
    state: dict = field(default_factory=dict)  # 設備回報的狀態；未確認時為送出的期望狀態
    message: str = ""


class StateStore:
    """資料夾內的 state.json：mock 驅動用來模擬設備狀態，也記錄未確認的指令。"""

    def __init__(self, data_dir: str) -> None:
        self.path = os.path.join(data_dir, "state.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except FileNotFoundError:
            self.data = {}
        self.data.setdefault("devices", {})
        self.data.setdefault("pending", {})

    def get(self, device_id: str) -> dict | None:
        return self.data["devices"].get(device_id)

    def put(self, device_id: str, state: dict) -> None:
        self.data["devices"][device_id] = {**state, "updated_at": datetime.now().isoformat(timespec="seconds")}
        self.data["pending"].pop(device_id, None)

    def get_pending(self, device_id: str) -> dict | None:
        return self.data["pending"].get(device_id)

    def put_pending(self, device_id: str, state: dict) -> None:
        self.data["pending"][device_id] = {**state, "sent_at": datetime.now().isoformat(timespec="seconds")}

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)


class Driver:
    """驅動基底類別。config 來自 devices.json 的 drivers.<name>（可能為空 dict）。"""

    name = "base"

    def __init__(self, config: dict, store: StateStore) -> None:
        self.config = config
        self.store = store

    def apply(self, device: dict, desired: dict) -> DriverResult:  # pragma: no cover - 介面
        raise NotImplementedError

    def read(self, device: dict) -> dict | None:  # pragma: no cover - 介面
        raise NotImplementedError


def _clean(state: dict) -> dict:
    return {"power": bool(state.get("power")), "value": state.get("value"), "mode": state.get("mode")}


class MockDriver(Driver):
    """模擬設備：狀態存在 state.json，永遠立即確認。"""

    name = "mock"

    def apply(self, device: dict, desired: dict) -> DriverResult:
        state = _clean(desired)
        self.store.put(device["id"], state)
        return DriverResult(acknowledged=True, state=state, message="mock 設備已確認")

    def read(self, device: dict) -> dict | None:
        stored = self.store.get(device["id"])
        return _clean(stored) if stored else _clean(device.get("default_state") or {})


class MockNoAckDriver(Driver):
    """模擬「送出指令但設備從不回報」的設備（例如只能單向發送的紅外線遙控）。"""

    name = "mock_noack"

    def apply(self, device: dict, desired: dict) -> DriverResult:
        state = _clean(desired)
        self.store.put_pending(device["id"], state)
        return DriverResult(acknowledged=False, state=state, message="指令已送出，設備沒有回報")

    def read(self, device: dict) -> dict | None:
        return None  # 無法得知真實狀態


class HomeAssistantDriver(Driver):
    """TODO：Home Assistant REST API。

    規劃：設備加上 `entity_id`（例如 climate.living_room）；
    apply → POST {base_url}/api/services/<domain>/<service>（Authorization: Bearer <token>），
            成功後 GET /api/states/<entity_id> 比對狀態，相符才 acknowledged=True；
    read  → GET /api/states/<entity_id> 轉成 {power, value, mode}。
    base_url / token 由 config 指定的環境變數取得（devices.json 的 drivers.home_assistant）。
    """

    name = "home_assistant"

    def apply(self, device: dict, desired: dict) -> DriverResult:
        raise DriverError("Home Assistant 驅動尚未實作")

    def read(self, device: dict) -> dict | None:
        raise DriverError("Home Assistant 驅動尚未實作")


class MqttDriver(Driver):
    """TODO：MQTT（需要第三方套件，如 paho-mqtt；屆時在技能內加 requirements.txt）。

    規劃：apply → publish {topic_prefix}/<device id>/set，等待 {topic_prefix}/<device id>/state
    在逾時內回報相符狀態才 acknowledged=True；逾時則 acknowledged=False。
    """

    name = "mqtt"

    def apply(self, device: dict, desired: dict) -> DriverResult:
        raise DriverError("MQTT 驅動尚未實作")

    def read(self, device: dict) -> dict | None:
        raise DriverError("MQTT 驅動尚未實作")


DRIVERS: dict[str, type[Driver]] = {
    cls.name: cls for cls in (MockDriver, MockNoAckDriver, HomeAssistantDriver, MqttDriver)
}


def get_driver(name: str, registry_config: dict, store: StateStore) -> Driver:
    cls = DRIVERS.get(name)
    if cls is None:
        raise DriverError(f"未知的家電驅動「{name}」")
    return cls((registry_config.get("drivers") or {}).get(name) or {}, store)
