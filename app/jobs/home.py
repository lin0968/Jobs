"""模擬的智慧家電（沒有實體設備）。狀態存在 data/home.json，可以模擬「設備離線」來展示失敗畫面。

之後接上真的家電時，只要換掉 Home.apply() 裡改狀態的那一段，改成送指令給設備、等設備回報即可。
"""
import json
import threading
from dataclasses import dataclass

KINDS = {"ac": "冷氣", "light": "燈", "tv": "電視", "fan": "風扇", "dehumidifier": "除濕機", "purifier": "空氣清淨機"}
MODES = {"cool": "冷房", "dry": "除濕", "fan": "送風", "heat": "暖氣", "auto": "自動"}
FANS = {"auto": "自動風量", "low": "弱風", "mid": "中風", "high": "強風"}
TEMP_RANGE = (16, 30)

DEFAULT = [
    {"room": "客廳", "kind": "ac", "power": False, "temp": 26, "mode": "cool", "fan": "auto"},
    {"room": "臥室", "kind": "ac", "power": False, "temp": 26, "mode": "cool", "fan": "auto"},
    {"room": "客廳", "kind": "light", "power": False},
    {"room": "臥室", "kind": "light", "power": False},
    {"room": "客廳", "kind": "tv", "power": False},
    {"room": "客廳", "kind": "fan", "power": False},
    {"room": "客廳", "kind": "dehumidifier", "power": False},
]


class DeviceError(Exception):
    pass


@dataclass
class Result:
    device: dict
    changed: str            # 給人看的結果，例如「客廳冷氣調到 26 度」


class Home:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.offline = False            # 設定頁「模擬設備離線」
        try:
            self.devices = json.loads(path.read_text("utf-8"))
            assert isinstance(self.devices, list) and self.devices
        except (OSError, ValueError, AssertionError):
            self.devices = [dict(d) for d in DEFAULT]

    def save(self):
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.devices, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.path)

    @staticmethod
    def name(d: dict) -> str:
        return f"{d['room']}{KINDS[d['kind']]}"

    def find(self, kind: str, room: str | None) -> dict | None:
        """找設備：有指定房間就找那間；沒指定時，只有一台就是它，否則以客廳為準。"""
        same = [d for d in self.devices if d["kind"] == kind]
        if room:
            return next((d for d in same if d["room"] == room), None)
        if len(same) == 1:
            return same[0]
        return next((d for d in same if d["room"] == "客廳"), same[0] if same else None)

    def apply(self, kind: str, room: str | None, action: str, value=None) -> Result:
        """action：on／off／set（溫度）／up／down（相對溫度）／mode／fan。設備離線或做不到時丟出 DeviceError。"""
        with self.lock:
            return self._apply(kind, room, action, value)

    def _apply(self, kind, room, action, value) -> Result:
        d = self.find(kind, room)
        if d is None:
            where = room or ""
            raise DeviceError(f"找不到{where}{KINDS.get(kind, '這個設備')}")
        if self.offline:
            raise DeviceError(f"{self.name(d)}暫時無法連線")
        name = self.name(d)
        if action == "on":
            d["power"] = True
            changed = f"{name}已打開"
        elif action == "off":
            d["power"] = False
            changed = f"{name}已關閉"
        elif action in ("set", "up", "down"):
            if kind != "ac":
                raise DeviceError(f"{name}不能調溫度")
            temp = int(value) if action == "set" else d["temp"] + (int(value or 1) * (1 if action == "up" else -1))
            low, high = TEMP_RANGE
            if not low <= temp <= high:
                raise DeviceError(f"冷氣只能設定 {low} 到 {high} 度")
            d.update(power=True, temp=temp)
            changed = f"{name}調到 {temp} 度"
        elif action == "mode":
            if kind != "ac" or value not in MODES:
                raise DeviceError(f"{name}沒有這個模式")
            d.update(power=True, mode=value)
            changed = f"{name}改成{MODES[value]}模式"
        elif action == "fan":
            if kind != "ac" or value not in FANS:
                raise DeviceError(f"{name}沒有這個風量")
            d.update(power=True, fan=value)
            changed = f"{name}改成{FANS[value]}"
        else:
            raise DeviceError("不知道要怎麼操作")
        self.save()
        return Result(dict(d), changed)

    def all_off(self) -> list[str]:
        with self.lock:
            if self.offline:
                raise DeviceError("家電暫時無法連線")
            turned = [self.name(d) for d in self.devices if d.get("power")]
            for d in self.devices:
                d["power"] = False
            self.save()
            return turned

    @staticmethod
    def card(d: dict) -> dict:
        """給畫面用的設備卡（UI-08）。"""
        name = Home.name(d)
        if d["kind"] == "ac":
            value = f"{d['temp']}°C" if d.get("power") else "關閉"
            return {"kind": "ac", "title": name, "title2": f"{name}已設定", "art": "ac" if d.get("power") else "acOffline",
                    "value": value, "mode": f"{MODES[d['mode']]}模式" if d.get("power") else "",
                    "fan": FANS[d["fan"]] if d.get("power") else ""}
        art = {"light": "light", "tv": "tv", "fan": "fan"}.get(d["kind"], "homePower")
        return {"kind": d["kind"], "title": name, "title2": f"{name}已{'打開' if d.get('power') else '關閉'}",
                "art": art, "value": "開啟" if d.get("power") else "關閉", "mode": "", "fan": ""}
