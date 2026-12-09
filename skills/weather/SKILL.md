---
name: weather
description: 查詢城市今天、明天或後天的天氣預報（溫度、天氣狀況、降雨機率、風速、濕度），並在畫面顯示天氣卡。使用者問「明天高雄天氣如何」「今天會下雨嗎」「要不要帶傘」時使用。
version: 0.1.0
requires:
  runtimes: [python]
tags: [info, weather]
---

# 天氣

資料來源：[Open-Meteo](https://open-meteo.com/)（免費、不需金鑰）。台灣縣市與常見景點座標內建，
其他地名才會呼叫 Open-Meteo 地名查詢。對外只送出地名或經緯度。

## 什麼時候用

- 使用者問某地今天／明天／後天的天氣、溫度、會不會下雨、要不要帶傘、適不適合出門。
- 使用者沒說城市時：若對話中提過地點就用那個地點；否則省略 `city`，工具會用家裡的所在地（`JOBS_WEATHER_CITY`）；沒設定時工具會回報，再問使用者。
- 「下週」等超過後天的日期目前不支援，請如實告知只能查到後天，並直接告訴他後天的天氣。

## 工具

`weather_forecast(city?, day)`
- `city`：城市或地名，例如「高雄」「台北市」「東京」；可省略（用家裡的所在地）。
- `day`：`today`（預設）、`tomorrow` 或 `day_after_tomorrow`。

成功時畫面會自動顯示 `weather` 卡（UI-06），`content` 是給你的完整數據與一句建議。

## 回答風格

- 卡片已經顯示數字，口頭回答一到兩句即可，例如：「高雄明天晴時多雲，最高 31 度，降雨機率 10%，很適合出門。」
- 失敗（`ok: false`）時照實說，例如「目前查不到天氣資料，可能是網路的問題，要再試一次嗎？」；`retryable: true` 才建議重試。
- 找不到地名時，請使用者換個說法或說得更完整（例如加上縣市）。

## 開發說明

- 環境變數 `JOBS_WEATHER_CITY`：家裡的所在地（例如 `台北`），使用者沒說城市時使用；agent 啟動時的環境變數會傳給技能。
- 環境變數 `JOBS_WEATHER_MOCK=1`：不連網，改用 `scripts/fixtures/` 的假資料（測試用）。
- `JOBS_WEATHER_GEOCODE_URL`、`JOBS_WEATHER_FORECAST_URL`：可覆蓋 API 位址（測試網路失敗用）。
