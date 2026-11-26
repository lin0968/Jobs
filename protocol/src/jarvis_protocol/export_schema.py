"""把 Pydantic 模型匯出為 JSON Schema，寫到 protocol/schema/。

用法（在 protocol/ 目錄下）：
    python -m jarvis_protocol.export_schema
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import TypeAdapter

from .hardware import HardwareCommand
from .models import PROTOCOL_VERSION, ClientMessage, RobotSnapshot, ServerMessage

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"

TARGETS: dict[str, object] = {
    "robot_snapshot": RobotSnapshot,
    "client_message": ClientMessage,
    "server_message": ServerMessage,
    "hardware_command": HardwareCommand,
}


def build_schemas() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for name, target in TARGETS.items():
        schema = TypeAdapter(target).json_schema(mode="serialization")
        schema["title"] = "".join(p.capitalize() for p in name.split("_"))
        schema["x-protocol-version"] = PROTOCOL_VERSION
        out[name] = schema
    return out


def main() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for name, schema in build_schemas().items():
        path = SCHEMA_DIR / f"{name}.json"
        path.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
