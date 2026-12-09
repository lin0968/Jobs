"""weather_forecast 測試（離線：JOBS_WEATHER_MOCK）。"""
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
MOCK = {"JOBS_WEATHER_MOCK": "1"}


def test_tomorrow_builtin_city(run_tool):
    run = run_tool(SKILL_DIR, "weather_forecast", {"city": "高雄市", "day": "tomorrow"}, env=MOCK)
    assert run.returncode == 0
    assert run.result["ok"] is True
    assert run.card == {
        "kind": "weather",
        "location": "高雄",
        "day_label": "明日天氣",
        "temp_c": 31,
        "condition": "晴時多雲",
        "icon": "partly_cloudy",
        "rain_pct": 10,
        "wind_kmh": 12,
        "humidity_pct": 65,
        "summary": "高雄明天 22 到 31 度，天氣不錯，適合外出。",
    }
    assert "最高 31 度" in run.result["content"]


def test_today_uses_current_conditions(run_tool):
    run = run_tool(SKILL_DIR, "weather_forecast", {"city": "臺北"}, env=MOCK)
    card = run.card
    assert card["location"] == "台北"
    assert card["day_label"] == "今日天氣"
    assert card["temp_c"] == 27
    assert card["condition"] == "小雨"
    assert card["icon"] == "rain"
    assert card["summary"] == "台北今天 21 到 29 度，很可能會下雨，出門記得帶傘。"


def test_geocoded_city(run_tool):
    run = run_tool(SKILL_DIR, "weather_forecast", {"city": "東京", "day": "tomorrow"}, env=MOCK)
    assert run.result["ok"] is True
    assert run.card["location"] == "東京（日本）"


def test_unknown_city(run_tool):
    run = run_tool(SKILL_DIR, "weather_forecast", {"city": "不存在的地方"}, env=MOCK)
    assert run.result["ok"] is False
    assert run.result["retryable"] is False
    assert "找不到" in run.result["error"]


def test_invalid_params(run_tool):
    assert run_tool(SKILL_DIR, "weather_forecast", {}, env=MOCK).result["ok"] is False
    bad_day = run_tool(SKILL_DIR, "weather_forecast", {"city": "高雄", "day": "後天"}, env=MOCK)
    assert bad_day.result["ok"] is False


def test_simulated_offline_is_retryable(run_tool):
    run = run_tool(SKILL_DIR, "weather_forecast", {"city": "高雄"}, env={"JOBS_WEATHER_MOCK": "offline"})
    assert run.result == {"type": "result", "ok": False, "error": run.result["error"], "retryable": True}


def test_real_network_failure_is_retryable(run_tool):
    # 連到本機未開啟的埠：真的走 urllib，但不需要網路
    env = {"JOBS_WEATHER_MOCK": "", "JOBS_WEATHER_FORECAST_URL": "http://127.0.0.1:9/v1/forecast"}
    run = run_tool(SKILL_DIR, "weather_forecast", {"city": "高雄"}, env=env)
    assert run.result["ok"] is False
    assert run.result["retryable"] is True


def test_day_after_tomorrow(run_tool):
    run = run_tool(SKILL_DIR, "weather_forecast", {"city": "台北", "day": "day_after_tomorrow"}, env=MOCK)
    assert run.result["ok"] is True
    assert run.card["day_label"] == "後天天氣"


def test_default_city_from_env(run_tool):
    run = run_tool(SKILL_DIR, "weather_forecast", {"day": "today"}, env={**MOCK, "JOBS_WEATHER_CITY": "高雄"})
    assert run.card["location"] == "高雄"
    missing = run_tool(SKILL_DIR, "weather_forecast", {}, env={**MOCK, "JOBS_WEATHER_CITY": ""})
    assert missing.result["ok"] is False
    assert missing.result["error"] == "想查哪個城市的天氣呢？"
