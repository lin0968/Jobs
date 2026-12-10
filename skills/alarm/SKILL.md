---
name: alarm
description: 設定、查詢、取消鬧鐘。使用者說「明天早上七點叫我」「設一個晚上十點的鬧鐘」「我有哪些鬧鐘」「取消七點的鬧鐘」時使用。
version: 0.1.0
requires:
  runtimes: [python]
tags: [productivity, time]
---

# 鬧鐘

## 什麼時候用

- 設定：「明天早上 7 點叫我起床」這類指定時刻的鬧鐘。
  （「X 分鐘後提醒我」這類倒數計時目前沒有專用工具；請換算成時刻再用 `alarm_set`，並告訴使用者設在幾點。）
- 查詢：「我設了哪些鬧鐘」。
- 相對時間：「十分鐘後」「半小時後叫我」→ `alarm_set(in_minutes=10)`，不要自己換算成時刻。
- 延後／提早：「再延後十分鐘」→ `alarm_set(shift_minutes=10)`；指定哪一個用 `target_time`／`target_day`／`target_label`（「吃藥那個延後十分鐘」→ `target_label=吃藥`）。絕對不要用 `alarm_cancel` 延後。
- 「再提醒一次」「開會前十分鐘也提醒」「另外加一個」是**新增**一個鬧鐘（用 `time` 或算好的時間，不帶 `replace`、不用 `shift_minutes`），原本的要留著；只有「延後／提早／改成」才是修改。
- 修改剛剛那個：「改成二十分鐘後」「延後到八點」→ `alarm_set(..., replace="latest")`，會取代最近設定的鬧鐘（沿用原本名稱），不會多出一個。
- 一次取消好幾個：「明天那些不要了」「兩個都刪」→ `alarm_cancel_matching(label=... 或 day=...)`（一次呼叫、會跳確認卡；「嚇媽」符合嚇媽1～6）；只說「那個／一個」時用 `alarm_cancel`，同時間有好幾個時用 `label` 選或先問使用者，不可以自己一起刪。
- 全部刪掉：`alarm_cancel_all`（工具設定 confirm，會先跳確認卡）。
- 取消：直接呼叫 `alarm_cancel`（工具設定 confirm，會先跳確認卡），不必先列出。「取消明天六點半那個」→ `time=06:30, day=tomorrow`；「取消剛剛那個」→ `latest=true`；只有一個鬧鐘時可以不給參數。符合的不只一個時，工具會回報，再問使用者要哪一個。

## 工具

- `alarm_set(time, day?, label?)`
  - `time`：24 小時制 `HH:MM`。把口語換算好：「早上七點」→ `07:00`、「晚上七點半」→ `19:30`、「中午」→ `12:00`。
    使用者沒說上午或下午而且有歧義（例如「六點」）時，先問清楚。
  - `day`：`today`、`tomorrow`、`day_after_tomorrow`（後天）、`in_N_days`（N 天後；「大後天」＝`in_3_days`）或 `YYYY-MM-DD`；省略＝下一次出現的該時刻（現在 22:00 設 07:00 → 明天 07:00）。
  - `label`：可選，例如「起床」「吃藥」。
  - 成功時畫面顯示 `quick_done` 卡（鬧鐘已設定／07:00／明天早上）。
- `alarm_list()`：回傳未來的鬧鐘（含 `id`），畫面顯示 `info` 卡。
- `alarm_cancel(time?, day?, latest?, id?)`：取消指定鬧鐘，畫面顯示 `quick_done` 卡（鬧鐘已取消）。錯誤訊息會直接給使用者看，因此用口語、不提 id。

## 回答風格

- 一句話確認即可：「好的，明天早上 7 點叫你起床。」
- 時間已過（`ok: false`）時如實說明，並詢問是否改設明天。

## 重要：響鈴由 agent 負責

本技能只**記錄**鬧鐘，不會自己響。到時間播放鈴聲、顯示畫面是 agent 的工作（TODO：agent 尚未實作排程）。
agent 讀取 `$JOBS_DATA_DIR/alarms.json`：

```json
{
  "version": 1,
  "alarms": [
    { "id": "3f2a9c1d", "at": "2026-12-10T07:00:00", "label": "起床", "created_at": "2026-12-09T22:10:00" }
  ]
}
```

- `at` 為**本機時區**的 ISO 8601（無時區後綴）。
- 已過期超過 1 小時的鬧鐘會在下次寫入時被清除。
- 寫入採「先寫 `.tmp` 再取代」，agent 讀到的一定是完整檔案。

## 開發說明

- 測試用環境變數 `JOBS_NOW`（例如 `2026-12-09T22:00`）可固定「現在時間」。
