"""鬧鐘與提醒：存在 data/alarms.json，程式開著時每秒檢查一次，到點就響（鬧鐘）或唸出提醒內容。"""
import json
import time
import uuid
from datetime import datetime, timedelta


class Alarms:
    def __init__(self, path):
        self.path = path
        try:
            self.items = json.loads(path.read_text("utf-8"))
            assert isinstance(self.items, list)
        except (OSError, ValueError, AssertionError):
            self.items = []

    def save(self):
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.path)

    def add(self, at: datetime, label: str = "", kind: str = "alarm") -> dict:
        item = {"id": uuid.uuid4().hex[:8], "at": at.strftime("%Y-%m-%d %H:%M"), "label": label.strip(),
                "kind": kind, "created": time.strftime("%Y-%m-%d %H:%M")}
        self.items.append(item)
        self.items.sort(key=lambda a: a["at"])
        self.save()
        return item

    def due(self, now: datetime | None = None) -> list[dict]:
        """取出已經到點的項目（同時從清單移除）。程式關著時錯過超過一小時的就不響了。"""
        now = now or datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M")
        late = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
        ready = [a for a in self.items if a["at"] <= stamp]
        if ready:
            self.items = [a for a in self.items if a["at"] > stamp]
            self.save()
        return [a for a in ready if a["at"] >= late]

    def upcoming(self) -> list[dict]:
        return list(self.items)

    def clear(self) -> int:
        n = len(self.items)
        self.items = []
        self.save()
        return n

    def snooze(self, item: dict, minutes: int = 5) -> dict:
        at = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=minutes)
        return self.add(at, item.get("label", ""), item.get("kind", "alarm"))

    @staticmethod
    def when(item: dict) -> datetime:
        return datetime.strptime(item["at"], "%Y-%m-%d %H:%M")
