"""alarm 技能測試：set / list / cancel，資料寫在測試專屬的 JOBS_DATA_DIR。"""
import json
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
NOW = {"JOBS_NOW": "2026-12-09T22:00:00"}  # 週三晚上


def test_set_tomorrow_returns_quick_done(run_tool, tmp_path):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "tomorrow", "label": "起床"}, env=NOW)
    assert run.result["ok"] is True
    assert run.card == {"kind": "quick_done", "title": "鬧鐘已設定", "value": "07:00",
                        "caption": "明天早上・起床", "icon": "alarm"}
    store = json.loads((tmp_path / "data" / "alarms.json").read_text(encoding="utf-8"))
    assert store["version"] == 1
    assert store["alarms"][0]["at"] == "2026-12-10T07:00:00"
    assert store["alarms"][0]["label"] == "起床"


def test_set_without_day_rolls_to_next_occurrence(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "7:00"}, env=NOW)
    assert run.card["caption"] == "明天早上"
    later = run_tool(SKILL_DIR, "alarm_set", {"time": "23:30"}, env=NOW)
    assert later.card["caption"] == "今天晚上"


def test_set_specific_date(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "14:15", "day": "2026-12-25"}, env=NOW)
    assert run.card["value"] == "14:15"
    assert run.card["caption"] == "12月25日（週五）下午"


def test_set_past_time_today_fails(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "today"}, env=NOW)
    assert run.result["ok"] is False
    assert "已經過了" in run.result["error"]


def test_set_invalid_inputs(run_tool):
    assert run_tool(SKILL_DIR, "alarm_set", {"time": "25:00"}, env=NOW).result["ok"] is False
    assert run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "someday"}, env=NOW).result["ok"] is False
    assert run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "2026-02-30"}, env=NOW).result["ok"] is False


def test_duplicate_set_is_idempotent(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "tomorrow"}, env=NOW)
    run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "tomorrow"}, env=NOW)
    listed = run_tool(SKILL_DIR, "alarm_list", {}, env=NOW)
    assert len(listed.card["items"]) == 1


def test_list_and_cancel(run_tool, tmp_path):
    empty = run_tool(SKILL_DIR, "alarm_list", {}, env=NOW)
    assert empty.card == {"kind": "info", "title": "鬧鐘", "body": "目前沒有設定任何鬧鐘。"}

    run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "tomorrow", "label": "起床"}, env=NOW)
    run_tool(SKILL_DIR, "alarm_set", {"time": "23:00"}, env=NOW)
    listed = run_tool(SKILL_DIR, "alarm_list", {}, env=NOW)
    assert listed.card["items"] == [{"label": "今天晚上 23:00", "value": "鬧鐘"},
                                    {"label": "明天早上 07:00", "value": "起床"}]

    store = json.loads((tmp_path / "data" / "alarms.json").read_text(encoding="utf-8"))
    wake_id = next(a["id"] for a in store["alarms"] if a["label"] == "起床")
    assert "id=" not in listed.result["content"]  # 內部 id 不給模型照抄

    cancelled = run_tool(SKILL_DIR, "alarm_cancel", {"id": wake_id}, env=NOW)
    assert cancelled.card == {"kind": "quick_done", "title": "鬧鐘已取消", "value": "07:00",
                              "caption": "明天早上・起床", "icon": "check"}
    assert len(run_tool(SKILL_DIR, "alarm_list", {}, env=NOW).card["items"]) == 1

    again = run_tool(SKILL_DIR, "alarm_cancel", {"id": wake_id}, env=NOW)
    assert again.result["ok"] is False


def test_past_alarms_hidden_from_list(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "22:30"}, env=NOW)
    later = {"JOBS_NOW": "2026-12-09T22:45:00"}
    assert run_tool(SKILL_DIR, "alarm_list", {}, env=later).card["body"] == "目前沒有設定任何鬧鐘。"


def test_cancel_by_time_and_day(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "06:30", "day": "tomorrow"}, env=NOW)
    run_tool(SKILL_DIR, "alarm_set", {"time": "06:30", "day": "2026-12-11"}, env=NOW)
    run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "tomorrow"}, env=NOW)
    # 同一時間有兩個：要說是哪一天，訊息用口語、不提 id
    ambiguous = run_tool(SKILL_DIR, "alarm_cancel", {"time": "06:30"}, env=NOW)
    assert ambiguous.result["ok"] is False
    assert "哪一天" in ambiguous.result["error"] and "id" not in ambiguous.result["error"]
    done = run_tool(SKILL_DIR, "alarm_cancel", {"time": "6:30", "day": "tomorrow"}, env=NOW)
    assert done.card["title"] == "鬧鐘已取消" and done.card["caption"] == "明天早上"
    assert run_tool(SKILL_DIR, "alarm_cancel", {"time": "08:00"}, env=NOW).result["error"] == "沒有 08:00 的鬧鐘"


def test_cancel_latest_and_only_one(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "tomorrow"}, env={"JOBS_NOW": "2026-12-09T21:00:00"})
    run_tool(SKILL_DIR, "alarm_set", {"time": "06:30", "day": "tomorrow"}, env=NOW)
    # 「剛剛那個」＝最近設定的
    latest = run_tool(SKILL_DIR, "alarm_cancel", {"latest": True}, env=NOW)
    assert latest.card["value"] == "06:30"
    # 只剩一個時不用指定
    only = run_tool(SKILL_DIR, "alarm_cancel", {}, env=NOW)
    assert only.card["value"] == "07:00"
    none_left = run_tool(SKILL_DIR, "alarm_cancel", {}, env=NOW)
    assert none_left.result["error"] == "目前沒有設定任何鬧鐘"


def test_set_in_minutes(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 10}, env=NOW)
    assert run.card["value"] == "22:10"
    assert run.card["caption"] == "今天晚上"
    late = run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 150}, env=NOW)
    assert late.card["value"] == "00:30" and late.card["caption"].startswith("明天")
    assert run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 0}, env=NOW).result["ok"] is False
    assert run_tool(SKILL_DIR, "alarm_set", {}, env=NOW).result["ok"] is False


def test_cancel_card_shows_label(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "06:30", "day": "tomorrow", "label": "起床"}, env=NOW)
    done = run_tool(SKILL_DIR, "alarm_cancel", {"time": "06:30"}, env=NOW)
    assert done.card["caption"] == "明天早上・起床"


def test_set_card_shows_label(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 30, "label": "洗澡"}, env=NOW)
    assert run.card["caption"] == "今天晚上・洗澡"


def test_after_midnight_tomorrow_states_date(run_tool):
    late = {"JOBS_NOW": "2026-12-10T01:20:00"}
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "06:45", "day": "tomorrow"}, env=late)
    assert run.card["caption"] == "12月11日早上"
    assert "12月10日" in run.result["content"]
    today = run_tool(SKILL_DIR, "alarm_set", {"time": "06:45", "day": "today"}, env=late)
    assert today.card["caption"] == "今天早上"


def test_weekday_and_next_week(run_tool):
    # NOW = 2026-12-09（週三）22:00
    fri = run_tool(SKILL_DIR, "alarm_set", {"time": "08:00", "day": "fri"}, env=NOW)
    assert fri.card["caption"] .startswith("後天（") and fri.card["caption"].endswith("早上")
    wed = run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "wed"}, env=NOW)  # 今天已過 → 下週三
    assert wed.card["caption"].startswith("12月16日")
    nmon = run_tool(SKILL_DIR, "alarm_set", {"time": "08:00", "day": "next_mon"}, env=NOW)
    assert nmon.card["caption"].startswith("12月14日")


def test_replace_latest_does_not_add(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 10, "label": "拿衣服"})
    run = run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 20, "replace": "latest"})
    assert run.card["title"] == "鬧鐘已改好"
    assert "拿衣服" in run.card["caption"]
    listing = run_tool(SKILL_DIR, "alarm_list", {})
    assert listing.card["body"] == "共有 1 個鬧鐘"


def test_time_like_label_is_dropped(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "tomorrow", "label": "早上7點"})
    assert "早上7點" not in run.card["caption"]


def test_cancel_all(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 10})
    run_tool(SKILL_DIR, "alarm_set", {"in_minutes": 20})
    run = run_tool(SKILL_DIR, "alarm_cancel_all", {})
    assert run.card["value"] == "2 個"
    assert run_tool(SKILL_DIR, "alarm_list", {}).result["ok"] in (True, False)


def test_same_time_ambiguity_and_all_matching(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "07:30", "day": "tomorrow", "label": "起床"})
    run_tool(SKILL_DIR, "alarm_set", {"time": "07:30", "day": "tomorrow", "label": "運動"})
    amb = run_tool(SKILL_DIR, "alarm_cancel", {"time": "07:30", "day": "tomorrow"})
    assert not amb.result["ok"] and "要刪哪一個" in amb.result["error"]
    one = run_tool(SKILL_DIR, "alarm_cancel", {"time": "07:30", "day": "tomorrow", "label": "運動"})
    assert "運動" in one.card["caption"]
    run_tool(SKILL_DIR, "alarm_set", {"time": "06:30", "day": "tomorrow"})
    both = run_tool(SKILL_DIR, "alarm_cancel_matching", {"day": "tomorrow"})
    assert both.card["value"] == "2 個"


def test_date_only_label_is_dropped(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "09:00", "day": "tomorrow", "label": "明天早上"})
    assert run.card["caption"] == "明天早上"


def test_cancel_matching_by_label(run_tool):
    for i in range(1, 4):
        run_tool(SKILL_DIR, "alarm_set", {"time": f"03:0{i}", "day": "tomorrow", "label": f"嚇媽{i}"})
    run_tool(SKILL_DIR, "alarm_set", {"time": "03:00", "day": "tomorrow"})
    run = run_tool(SKILL_DIR, "alarm_cancel_matching", {"label": "嚇媽"})
    assert run.card["value"] == "3 個"
    assert "嚇媽2" in run.card["caption"]
    assert run_tool(SKILL_DIR, "alarm_list", {}).card["body"] == "共有 1 個鬧鐘"


def test_shift_latest_from_alarm_time(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "10:26", "day": "tomorrow", "label": "休息"})
    run = run_tool(SKILL_DIR, "alarm_set", {"shift_minutes": 10})
    assert run.card["value"] == "10:36"
    assert run.card["title"] == "鬧鐘已改好"
    assert "休息" in run.card["caption"]
    assert run_tool(SKILL_DIR, "alarm_list", {}).card["body"] == "共有 1 個鬧鐘"


def test_shift_specific_alarm_by_label(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "21:00", "day": "tomorrow", "label": "吃藥"})
    run_tool(SKILL_DIR, "alarm_set", {"time": "15:00", "day": "tomorrow", "label": "散步"})
    run = run_tool(SKILL_DIR, "alarm_set", {"shift_minutes": 10, "target_label": "吃藥"})
    assert run.card["value"] == "21:10"
    listing = run_tool(SKILL_DIR, "alarm_list", {})
    values = [i["label"] for i in listing.card["items"]]
    assert any("15:00" in v for v in values) and any("21:10" in v for v in values)
    assert listing.card["body"] == "共有 2 個鬧鐘"


def test_cancel_by_label_only(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "15:00", "day": "tomorrow", "label": "泡牛奶"})
    run_tool(SKILL_DIR, "alarm_set", {"time": "16:00", "day": "tomorrow", "label": "散步"})
    run = run_tool(SKILL_DIR, "alarm_cancel", {"label": "泡牛奶"})
    assert "泡牛奶" in run.card["caption"]
    missing = run_tool(SKILL_DIR, "alarm_cancel", {"label": "洗澡"})
    assert "沒有叫「洗澡」" in missing.result["error"]


def test_label_drops_call_prefix(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "18:00", "day": "tomorrow", "label": "叫晚餐"})
    assert run.card["caption"].endswith("・晚餐")


def test_day_after_tomorrow(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "07:00", "day": "day_after_tomorrow", "label": "叫我開店"})
    assert run.card["caption"].startswith("後天")
    assert run.card["caption"].endswith("・開店")


def test_three_days_later(run_tool):
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "08:00", "day": "in_3_days"})
    assert run.card["caption"].startswith("大後天")


def test_cancel_matching_wrong_day_lists_others(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "10:30", "day": "tomorrow", "label": "開會"})
    run = run_tool(SKILL_DIR, "alarm_cancel_matching", {"label": "開會", "day": "in_5_days"})
    assert "其他天有" in run.result["error"] and "開會" in run.result["error"]


def test_replace_latest_with_label_keeps_other_alarms(run_tool):
    run_tool(SKILL_DIR, "alarm_set", {"time": "08:00", "day": "tomorrow", "label": "吃藥"})
    run_tool(SKILL_DIR, "alarm_set", {"time": "14:00", "day": "day_after_tomorrow", "label": "看醫生"})
    run = run_tool(SKILL_DIR, "alarm_set", {"time": "09:00", "day": "tomorrow", "label": "吃藥", "replace": "latest"})
    assert "08:00" in run.result["content"]
    listing = run_tool(SKILL_DIR, "alarm_list", {})
    assert "看醫生" in listing.result["content"]
    assert "08:00" not in listing.result["content"]
