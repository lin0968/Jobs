"""smart-home 技能測試（mock 驅動，離線）。"""
import json
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]


def test_set_ac_returns_confirmed_device_card(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "冷氣", "value": 26})
    assert run.result["ok"] is True
    assert run.card == {
        "kind": "device",
        "room": "客廳",
        "device": "冷氣",
        "device_icon": "ac",
        "value": "26",
        "unit": "°C",
        "attrs": [{"icon": "mode_cool", "label": "冷房模式"}, {"icon": "fan_auto", "label": "自動風量"}],
        "confirmed": True,
        "summary": "客廳冷氣已開啟，溫度 26°C，冷房模式。",
    }


def test_state_persists_between_runs(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "冷氣", "value": 24})
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "空調", "mode": "除濕"})
    assert run.card["value"] == "24"
    assert run.card["attrs"][0] == {"icon": "mode_dry", "label": "除濕模式"}
    status = run_tool(SKILL_DIR, "home_device_status", {"room": "客廳"})
    items = {i["label"]: i["value"] for i in status.card["items"]}
    assert items["客廳冷氣"] == "開啟・溫度 24°C・除濕模式"
    assert items["客廳燈"] == "關閉"


def test_power_off(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "臥室", "device": "燈", "power": False})
    assert run.card["value"] == "關閉"
    assert "unit" not in run.card and "attrs" not in run.card
    assert run.card["summary"] == "臥室燈已關閉。"


def test_noack_device_is_not_confirmed(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"device": "除濕機", "value": 50})
    assert run.result["ok"] is True
    assert run.card["confirmed"] is False
    assert "沒有回報" in run.card["summary"]
    assert "完成" not in run.card["summary"]
    status = run_tool(SKILL_DIR, "home_device_status", {"device": "除濕機"})
    assert "狀態未知" in status.card["items"][0]["value"]
    assert "最後送出的指令" in status.card["items"][0]["value"]


def test_ambiguous_and_unknown_devices(run_tool):
    ambiguous = run_tool(SKILL_DIR, "home_device_set", {"device": "冷氣", "value": 25})
    assert ambiguous.result["ok"] is False
    assert "哪個房間" in ambiguous.result["error"]
    unknown = run_tool(SKILL_DIR, "home_device_set", {"device": "洗衣機", "power": True})
    assert unknown.result["ok"] is False
    combined = run_tool(SKILL_DIR, "home_device_set", {"device": "臥室冷氣", "power": True})
    assert combined.card["room"] == "臥室"


def test_invalid_values(run_tool):
    out_of_range = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "冷氣", "value": 40})
    assert out_of_range.result["ok"] is False and "16–30°C" in out_of_range.result["error"]
    bad_mode = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "燈", "mode": "cool"})
    assert bad_mode.result["ok"] is False
    nothing = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "燈"})
    assert nothing.result["ok"] is False


def test_all_off_reports_unconfirmed_devices(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "電視", "power": True})
    run = run_tool(SKILL_DIR, "home_all_off", {})
    assert run.result["ok"] is True
    card = run.card
    assert card["kind"] == "info"
    assert card["title"] == "關閉指令已送出"  # 除濕機不回報，不能說「已關閉所有家電」
    items = {i["label"]: i["value"] for i in card["items"]}
    assert items["客廳電視"] == "已關閉"
    assert items["儲藏室除濕機"] == "指令已送出（未確認）"


def test_all_off_all_confirmed_and_data_dir_override(run_tool, tmp_path):
    registry = json.loads((SKILL_DIR / "devices.json").read_text(encoding="utf-8"))
    registry["devices"] = [d for d in registry["devices"] if d["driver"] == "mock"]
    (tmp_path / "data" / "devices.json").write_text(json.dumps(registry, ensure_ascii=False), encoding="utf-8")
    run = run_tool(SKILL_DIR, "home_all_off", {})
    assert run.card["title"] == "已關閉所有家電"


def test_tool_definition_requires_confirmation():
    tool = json.loads((SKILL_DIR / "tools" / "home_all_off.json").read_text(encoding="utf-8"))
    assert tool["confirm"] is True
    assert tool["confirm_template"] == "確定要關閉所有家電嗎？"


def test_unimplemented_driver_fails_cleanly(run_tool, tmp_path):
    registry = json.loads((SKILL_DIR / "devices.json").read_text(encoding="utf-8"))
    registry["devices"] = [dict(registry["devices"][0], driver="home_assistant")]
    (tmp_path / "data" / "devices.json").write_text(json.dumps(registry, ensure_ascii=False), encoding="utf-8")
    run = run_tool(SKILL_DIR, "home_device_set", {"device": "冷氣", "power": True})
    assert run.result["ok"] is False
    assert "尚未實作" in run.result["error"]


def test_simplified_room_name(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"device": "燈", "room": "卧室", "power": True})
    assert run.result["ok"] is True
    assert run.card["room"] == "臥室"


def test_all_rooms(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"device": "燈", "room": "全部", "power": False})
    assert run.result["ok"] is True
    assert run.card["kind"] == "info"
    assert {i["label"] for i in run.card["items"]} == {"客廳燈", "臥室燈"}
    assert all(i["value"] == "關閉" for i in run.card["items"])
    status = run_tool(SKILL_DIR, "home_device_status", {"device": "燈"})
    assert "開啟" not in status.result["content"].split("：", 1)[1]


def test_adjust_relative(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"device": "燈", "room": "臥室", "value": 60})
    dim = run_tool(SKILL_DIR, "home_device_set", {"device": "燈", "room": "臥室", "adjust": "down"})
    assert dim.card["value"] == "40"
    ac = run_tool(SKILL_DIR, "home_device_set", {"device": "冷氣", "room": "客廳", "value": 30})
    assert ac.card["value"] == "30"
    top = run_tool(SKILL_DIR, "home_device_set", {"device": "冷氣", "room": "客廳", "adjust": "up"})
    assert top.result["ok"] is False and "最高" in top.result["error"]
    cooler = run_tool(SKILL_DIR, "home_device_set", {"device": "冷氣", "room": "客廳", "adjust": "down"})
    assert cooler.card["value"] == "29"


def test_adjust_off_device_asks_first(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"device": "電視", "power": False})
    quieter = run_tool(SKILL_DIR, "home_device_set", {"device": "電視", "adjust": "down"})
    assert quieter.result["ok"] is False and "要先打開嗎" in quieter.result["error"]
    status = run_tool(SKILL_DIR, "home_device_status", {"device": "電視"})
    assert "關閉" in status.result["content"]


def test_wrong_room_does_not_switch_device(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"device": "除濕機", "room": "臥室", "power": True})
    assert run.result["ok"] is False
    assert "臥室沒有除濕機" in run.result["error"] and "儲藏室除濕機" in run.result["error"]


def test_adjust_amount(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"device": "冷氣", "room": "客廳", "value": 26})
    up2 = run_tool(SKILL_DIR, "home_device_set", {"device": "冷氣", "room": "客廳", "adjust": "up", "amount": 2})
    assert up2.card["value"] == "28"


def test_status_title_names_filtered_device(run_tool):
    # 只查燈時標題要寫「客廳的燈」，不可寫「客廳家電狀態／共 1 台」讓人以為客廳只有一台
    status = run_tool(SKILL_DIR, "home_device_status", {"room": "客廳", "device": "燈"})
    assert status.card["title"] == "客廳的燈"
    assert status.card["body"].startswith("1 台燈，")
    status = run_tool(SKILL_DIR, "home_device_status", {"room": "客廳"})
    assert status.card["title"] == "客廳家電狀態"


def test_adjust_beyond_range_says_so(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "冷氣", "value": 26})
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "冷氣", "adjust": "up", "amount": 50})
    assert run.card["value"] == "30"
    assert "最高只能到 30°C" in run.card["summary"]


def test_taiwanese_light_alias(run_tool):
    # 台語「電火」＝燈
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "電火", "power": False})
    assert run.result["ok"] is True
    assert run.card["device"] == "燈"


def test_single_device_without_room(run_tool):
    # 家裡只有一台電視：不說房間也直接做
    run = run_tool(SKILL_DIR, "home_device_set", {"device": "電視", "power": False})
    assert run.result["ok"] is True
    assert run.card["room"] == "客廳"


def test_unitless_value_has_label(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "電視", "value": 25})
    assert run.card["value"] == "音量 25"


def test_power_only_headline_says_on(run_tool):
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "電視", "power": True})
    assert run.card["value"] == "開啟"
    assert any(a["label"] == "音量 20" for a in run.card["attrs"])


def test_ac_power_on_resets_extreme_temperature(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"room": "臥室", "device": "冷氣", "value": 16})
    run_tool(SKILL_DIR, "home_device_set", {"room": "臥室", "device": "冷氣", "power": False})
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "臥室", "device": "冷氣", "power": True})
    assert run.card["value"] == "27"
    assert "太極端" in run.card["summary"]
    assert "太極端" in run.card["attrs"][0]["label"]


def test_tiny_percent_amount_uses_nudge(run_tool):
    run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "燈", "value": 70})
    run = run_tool(SKILL_DIR, "home_device_set", {"room": "客廳", "device": "燈", "adjust": "down", "amount": 1})
    assert run.card["value"] == "50"
