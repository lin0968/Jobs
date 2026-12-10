#!/usr/bin/env python3
"""智慧家電工具：home_device_set / home_device_status / home_all_off（exec.args 第一個參數選擇）。

設備清單：$JOBS_DATA_DIR/devices.json（若存在）否則用技能內建的 devices.json。
設備狀態與驅動：見 drivers.py 與 references/drivers.md。協定見 skills/SPEC.md §4。
"""
from __future__ import annotations

import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from drivers import DriverError, StateStore, get_driver  # noqa: E402

SKILL_DIR = os.environ.get("JOBS_SKILL_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ToolError(Exception):
    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def read_params() -> dict:
    raw = sys.stdin.buffer.read().decode("utf-8-sig").strip()
    if not raw:
        return {}
    try:
        params = json.loads(raw.splitlines()[0])
    except json.JSONDecodeError as e:
        raise ToolError(f"參數不是合法的 JSON：{e}") from e
    if not isinstance(params, dict):
        raise ToolError("參數必須是 JSON 物件")
    return params


def data_dir() -> str:
    path = os.environ.get("JOBS_DATA_DIR") or os.path.join(SKILL_DIR, ".data")
    os.makedirs(path, exist_ok=True)
    return path


def load_registry() -> dict:
    override = os.path.join(data_dir(), "devices.json")
    path = override if os.path.isfile(override) else os.path.join(SKILL_DIR, "devices.json")
    try:
        with open(path, encoding="utf-8") as f:
            registry = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ToolError(f"無法讀取設備清單 {path}：{e}") from e
    if not isinstance(registry.get("devices"), list):
        raise ToolError("設備清單格式錯誤：缺少 devices 陣列")
    return registry


# ---------- 比對設備 ----------

# 語音辨識或模型常把房間寫成簡體或俗寫
_VARIANTS = str.maketrans({"臺": "台", "卧": "臥", "厅": "廳", "厨": "廚", "灯": "燈", "电": "電", "视": "視"})

# room 填這些字時，代表「這種設備全部」
ALL_ROOMS = {"全部", "全家", "所有", "所有房間", "每個房間", "都", "all"}


def norm(text: str) -> str:
    return text.strip().translate(_VARIANTS).replace(" ", "").lower()


def is_all_rooms(room: str | None) -> bool:
    return bool(room) and norm(room) in {norm(r) for r in ALL_ROOMS}


def device_label(dev: dict) -> str:
    return f"{dev['room']}{dev['name']}"


def find_devices(devices: list[dict], room: str | None, query: str | None) -> list[dict]:
    room_n = norm(room) if room else None
    query_n = norm(query) if query else None
    found = []
    for dev in devices:
        names = [norm(dev["name"]), *(norm(a) for a in dev.get("aliases") or [])]
        if room_n and norm(dev["room"]) != room_n:
            continue
        if query_n and query_n not in names and query_n != norm(device_label(dev)):
            continue
        found.append(dev)
    return found


def pick_device(devices: list[dict], room: str | None, query: str) -> dict:
    found = find_devices(devices, room, query)
    if not found and room:
        # 只有 device 本身已含房間（「客廳冷氣」）時才忽略 room；
        # 否則（「臥室的除濕機」但臥室沒有）不可以自己換成別的房間
        found = [d for d in find_devices(devices, None, query) if norm(device_label(d)) == norm(query)]
        if not found:
            others = find_devices(devices, None, query)
            if others:
                where = "、".join(device_label(d) for d in others)
                raise ToolError(f"{room}沒有{query}。家裡的{query}在：{where}，要控制這台嗎？")
    if len(found) == 1:
        return found[0]
    if not found:
        names = "、".join(device_label(d) for d in devices)
        where = f"{room}的" if room else ""
        raise ToolError(f"找不到{where}「{query}」。目前可控制的設備：{names}")
    rooms = "還是".join(d["room"] for d in found)
    raise ToolError(f"要哪個房間的{query}呢？{rooms}？也可以說「全部的{query}」")


# ---------- 狀態轉文字 / 卡片 ----------

def fmt_number(x) -> str:
    return str(int(x)) if isinstance(x, (int, float)) and float(x).is_integer() else str(x)


def mode_label(dev: dict, mode: str | None) -> str | None:
    return (dev.get("modes") or {}).get(mode) if mode else None


def state_text(dev: dict, state: dict | None) -> str:
    if state is None:
        return "狀態未知（設備沒有回報）"
    if not state.get("power"):
        return "關閉"
    parts = ["開啟"]
    spec = dev.get("value") or {}
    if state.get("value") is not None:
        parts.append(f"{spec.get('label', '設定值')} {fmt_number(state['value'])}{spec.get('unit', '')}")
    if mode_label(dev, state.get("mode")):
        parts.append(mode_label(dev, state.get("mode")))
    return "・".join(parts)


def device_card(dev: dict, state: dict, confirmed: bool, summary: str, power_only: bool = False) -> dict:
    spec = dev.get("value") or {}
    card = {
        "kind": "device",
        "room": dev["room"],
        "device": dev["name"],
        "device_icon": dev.get("icon") if dev.get("icon") in ("ac", "light", "fan", "tv") else "generic",
        "value": "關閉",
        "confirmed": confirmed,
        "summary": summary,
    }
    if state.get("power"):
        card["value"] = fmt_number(state["value"]) if state.get("value") is not None else "開啟"
        if state.get("value") is not None and spec.get("unit"):
            card["unit"] = spec["unit"]
        elif state.get("value") is not None and spec.get("label"):
            # 沒有單位的數字（電視「20」）看不出是什麼，前面加上名稱：「音量 20」
            card["value"] = f"{spec['label']} {card['value']}"
        attrs = []
        if power_only and state.get("value") is not None:
            # 「電視打開」：大字寫「開啟」，音量／亮度放小字（大字「音量 20」會被以為在調音量）
            attrs.append({"icon": "generic", "label": f"{spec.get('label', '設定值')} {fmt_number(state['value'])}{spec.get('unit', '')}"})
            card["value"] = "開啟"
            card.pop("unit", None)
        if mode_label(dev, state.get("mode")):
            attrs.append({"icon": f"mode_{state['mode']}", "label": mode_label(dev, state["mode"])})
        attrs.extend(dev.get("extra_attrs") or [])
        if attrs:
            card["attrs"] = attrs
    return card


# ---------- 工具 ----------

def parse_changes(dev: dict, params: dict) -> dict:
    changes: dict = {}
    if params.get("power") is not None:
        if not isinstance(params["power"], bool):
            raise ToolError("power 必須是 true 或 false")
        changes["power"] = params["power"]
    if params.get("value") is not None:
        spec = dev.get("value")
        if not spec:
            raise ToolError(f"{device_label(dev)}沒有可調整的數值")
        value = params["value"]
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError as e:
                raise ToolError("value 必須是數字") from e
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ToolError("value 必須是數字")
        lo, hi = spec.get("min"), spec.get("max")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            raise ToolError(f"{device_label(dev)}的{spec.get('label', '數值')}只能設定在 "
                            f"{fmt_number(lo)}–{fmt_number(hi)}{spec.get('unit', '')} 之間")
        changes["value"] = int(value) if float(value).is_integer() else value
    if params.get("mode") is not None:
        modes = dev.get("modes") or {}
        mode = str(params["mode"]).strip()
        by_label = {label: key for key, label in modes.items()}
        by_label.update({label.removesuffix("模式"): key for key, label in modes.items()})
        if mode in modes:
            changes["mode"] = mode
        elif mode in by_label:
            changes["mode"] = by_label[mode]
        else:
            options = "、".join(f"{k}（{v}）" for k, v in modes.items()) or "無"
            raise ToolError(f"{device_label(dev)}不支援模式「{mode}」，可用：{options}")
    adjust = params.get("adjust")
    if adjust is not None and adjust not in ("up", "down"):
        raise ToolError("adjust 只能是 up（調高／調亮）或 down（調低／調暗）")
    if adjust and "value" in changes:
        raise ToolError("value 和 adjust 只能擇一")
    if adjust and not dev.get("value"):
        raise ToolError(f"{device_label(dev)}沒有可調整的數值")
    if not changes and not adjust:
        raise ToolError("請至少指定 power、value、adjust 或 mode 其中一項")
    if "power" not in changes:
        changes["power"] = True  # 調整數值或模式＝開機
    return changes


def adjusted_value(dev: dict, current: dict, direction: str, amount: float | None = None) -> float:
    """「調暗一點」「冷氣調低一點」：不必問百分比，依設備的 nudge（預設：範圍大的調 20%，否則一格）調一級。"""
    spec = dev["value"]
    lo, hi = spec.get("min", 0), spec.get("max", 100)
    nudge = spec.get("nudge") or (20 if hi - lo >= 50 else spec.get("step", 1))
    base = current.get("value")
    if base is None:
        base = (dev.get("default_state") or {}).get("value", lo if direction == "up" else hi)
    if amount is not None:
        nudge = amount
    value = base + nudge if direction == "up" else base - nudge
    value = max(lo, min(hi, value))
    if value == base:
        edge = "最高" if direction == "up" else "最低"
        raise ToolError(f"{device_label(dev)}的{spec.get('label', '數值')}已經是{edge}了")
    return int(value) if float(value).is_integer() else value


def home_device_set(params: dict) -> dict:
    query = params.get("device")
    if not isinstance(query, str) or not query.strip():
        raise ToolError("缺少參數 device（設備名稱，例如 冷氣）")
    room = params.get("room") if isinstance(params.get("room"), str) and params["room"].strip() else None
    registry = load_registry()
    if is_all_rooms(room):
        return set_all(registry, query, params)
    dev = pick_device(registry["devices"], room, query)
    content, card = set_one(registry, StateStore(data_dir()), dev, params)
    return {"content": content, "card": card}


def set_all(registry: dict, query: str, params: dict) -> dict:
    """同一種設備全部房間一起設定（「全部的燈關掉」）。"""
    devices = find_devices(registry["devices"], None, query)
    if not devices:
        names = "、".join(device_label(d) for d in registry["devices"])
        raise ToolError(f"找不到「{query}」。目前可控制的設備：{names}")
    store = StateStore(data_dir())
    items, lines, unconfirmed = [], [], []
    for dev in devices:
        content, card = set_one(registry, store, dev, params)
        lines.append(content)
        value = card["value"] + (card.get("unit") or "")
        if not card["confirmed"]:
            unconfirmed.append(device_label(dev))
            value = "已送出（未確認）"
        items.append({"label": device_label(dev), "value": value})
    if unconfirmed:
        body = f"{'、'.join(unconfirmed)}沒有回報，無法確認是否成功。"
    elif params.get("power") is False:
        body = f"{len(devices)} 台都關好了。"
    else:
        body = f"{len(devices)} 台都設定好了。"
    return {"content": "\n".join(lines),
            "card": {"kind": "info", "title": f"全部的{query}", "body": body, "items": items,
                     "summary": f"全部的{query}{body}"}}


def set_one(registry: dict, store: StateStore, dev: dict, params: dict) -> tuple[str, dict]:
    changes = parse_changes(dev, params)
    driver = get_driver(dev.get("driver", "mock"), registry, store)
    current = driver.read(dev) or store.get_pending(dev["id"]) or dict(dev.get("default_state") or {})
    if params.get("adjust"):
        # 「小聲一點」不代表要開機：關著的設備先問，不要自己打開
        if not current.get("power") and params.get("power") is not True:
            raise ToolError(f"{device_label(dev)}現在是關著的，要先打開嗎？")
        amount = params.get("amount")
        if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0):
            raise ToolError("amount 必須是正數")
        if amount is not None and (dev.get("value") or {}).get("unit") == "%" and amount < 5:
            # 「暗一點」模型常填 amount=1，亮度只降 1% 看不出來：小於 5% 一律用預設的一級
            amount = None
        changes["value"] = adjusted_value(dev, current, params["adjust"], amount)
    # 「調高 50 度」被限制在上限時要說出來，不可以只顯示「設定完成」
    clamp_note = ""
    # 冷氣從關機打開、又沒指定溫度：上次留下的極端溫度（16°C）不要照用，改用預設溫度並說明
    if (dev.get("type") == "ac" and changes.get("power") is True and not current.get("power")
            and "value" not in changes and current.get("value") is not None
            and not 20 <= current["value"] <= 28):
        default_value = (dev.get("default_state") or {}).get("value", 26)
        changes["value"] = default_value
        clamp_note = f"上次的溫度 {fmt_number(current['value'])}°C 太極端，已用 {fmt_number(default_value)}°C 開機。"
    spec = dev.get("value") or {}
    if params.get("adjust") and params.get("amount") is not None and "value" in changes:
        base = current.get("value")
        wanted = None if base is None else (base + params["amount"] if params["adjust"] == "up" else base - params["amount"])
        if wanted is not None and wanted != changes["value"]:
            edge = "最高" if params["adjust"] == "up" else "最低"
            clamp_note = f"{spec.get('label', '數值')}{edge}只能到 {changes['value']}{spec.get('unit', '')}，已調到{edge}。"
    desired = {**current, **changes}
    result = driver.apply(dev, desired)
    store.save()

    label = device_label(dev)
    state = result.state or desired
    described = state_text(dev, state)
    if result.acknowledged:
        if not state.get("power"):
            summary = f"{label}已關閉。"
        else:
            summary = f"{label}已開啟，" + "，".join(described.split("・")[1:]) + "。"
            summary = summary.replace("已開啟，。", "已開啟。")
        summary += clamp_note
        content = f"設備已確認：{label} 現在 {described}。{clamp_note}"
    else:
        summary = f"已送出指令給{label}，但設備沒有回報，無法確認是否成功。"
        content = (f"指令已送出但未確認：{label} 期望狀態為 {described}，設備沒有回報。"
                   f"請告訴使用者「指令已送出」，不要說已設定完成。")
    power_only = set(changes) == {"power"} and not params.get("adjust")
    card = device_card(dev, state, result.acknowledged, summary, power_only)
    if clamp_note and result.acknowledged:
        # 聽不到語音的人也要看得到「為什麼不是我說的數字」
        card.setdefault("attrs", []).insert(0, {"icon": "generic", "label": clamp_note.rstrip("。")})
    return content, card


def home_device_status(params: dict) -> dict:
    registry = load_registry()
    room = params.get("room") if isinstance(params.get("room"), str) and params["room"].strip() else None
    query = params.get("device") if isinstance(params.get("device"), str) and params["device"].strip() else None
    devices = find_devices(registry["devices"], room, query)
    if not devices:
        raise ToolError(f"找不到符合的設備（房間：{room or '不限'}，設備：{query or '不限'}）")
    store = StateStore(data_dir())
    items, lines, on_count = [], [], 0
    for dev in devices:
        state = get_driver(dev.get("driver", "mock"), registry, store).read(dev)
        text = state_text(dev, state)
        if state is None and store.get_pending(dev["id"]):
            text += f"；最後送出的指令：{state_text(dev, store.get_pending(dev['id']))}"
        if state and state.get("power"):
            on_count += 1
        items.append({"label": device_label(dev), "value": text})
        lines.append(f"- {device_label(dev)}（id={dev['id']}）：{text}")
    # 有指定設備時標題寫出設備，避免「客廳家電狀態／共 1 台」被看成客廳只有一台家電
    where = room or "家裡"
    title = f"{where}的{query}" if query else f"{where}家電狀態"
    noun = query or "設備"
    body = f"{len(devices)} 台{noun}，{on_count} 台開著"
    return {"content": f"{body}：\n" + "\n".join(lines),
            "card": {"kind": "info", "title": title, "body": body, "items": items}}


def home_all_off(_params: dict) -> dict:
    registry = load_registry()
    store = StateStore(data_dir())
    items, unconfirmed, failed = [], [], []
    for dev in registry["devices"]:
        label = device_label(dev)
        try:
            driver = get_driver(dev.get("driver", "mock"), registry, store)
            current = driver.read(dev) or store.get_pending(dev["id"]) or dict(dev.get("default_state") or {})
            result = driver.apply(dev, {**current, "power": False})
        except DriverError as e:
            failed.append(label)
            items.append({"label": label, "value": f"失敗：{e}"})
            continue
        if result.acknowledged:
            items.append({"label": label, "value": "已關閉"})
        else:
            unconfirmed.append(label)
            items.append({"label": label, "value": "指令已送出（未確認）"})
    store.save()

    if not unconfirmed and not failed:
        title, body = "已關閉所有家電", f"{len(items)} 台設備皆已確認關閉。"
    else:
        title = "關閉指令已送出"
        notes = []
        if unconfirmed:
            notes.append(f"{'、'.join(unconfirmed)}沒有回報，無法確認是否已關閉")
        if failed:
            notes.append(f"{'、'.join(failed)}指令送出失敗")
        body = "；".join(notes) + "。"
    content = f"{title}。{body}\n" + "\n".join(f"- {i['label']}：{i['value']}" for i in items)
    if len(failed) == len(items):
        raise ToolError(f"所有設備的關閉指令都失敗了：{body}", retryable=True)
    return {"content": content, "card": {"kind": "info", "title": title, "body": body, "items": items}}


COMMANDS = {"set": home_device_set, "status": home_device_status, "all_off": home_all_off}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        command = sys.argv[1] if len(sys.argv) > 1 else ""
        if command not in COMMANDS:
            raise ToolError(f"未知的子指令「{command}」（應為 set / status / all_off）")
        emit({"type": "result", "ok": True, **COMMANDS[command](read_params())})
    except (ToolError, DriverError) as e:
        emit({"type": "result", "ok": False, "error": str(e), "retryable": e.retryable})
    except Exception as e:
        traceback.print_exc()
        emit({"type": "result", "ok": False, "error": f"智慧家電工具內部錯誤：{e}", "retryable": False})
    return 0


if __name__ == "__main__":
    sys.exit(main())
