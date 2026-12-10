---
name: smart-home
description: 控制與查詢家中的家電（冷氣、燈、電風扇、電視、除濕機）：開關、調溫度／亮度／風速、切換模式、查狀態、一次關閉全部。使用者說「把客廳冷氣開到 26 度」「關燈」「家裡電器都關了嗎」「全部關掉」時使用。
version: 0.1.0
requires:
  runtimes: [python]
tags: [home, device]
---

# 智慧家電

> 目前使用**模擬設備**（`devices.json` 中 `driver: mock`），尚未接上真實家電。
> 驅動介面見 `references/drivers.md`。

## 什麼時候用

- 單一設備：開／關、調整數值、切換模式 → `home_device_set`
- 同一種設備全部房間：「全部的燈關掉」→ `home_device_set(device=燈, room=全部, power=false)`；只有使用者明確說「全部／所有」才這樣用，聽不出房間時要反問
- 相對調整：「調暗一點」「冷氣再冷一點」「小聲一點」→ `adjust=down`（調亮／調高／大聲 → `up`），不要問使用者要幾 %；有說幅度時加 `amount`（「調高兩度」→ `adjust=up, amount=2`）
- 想要「暗暗的就好」「微亮就好」「小夜燈那樣」（描述想要的亮度，不是「再暗一點」）→ 直接 `value=30`（燈關著時一起加 `power=true`）；「太亮了」→ `adjust=down`，不用填 amount
- 「適合睡覺的溫度」「睡覺用」→ 冷氣 `value=27`（不支援睡眠模式時不用反問，直接設溫度）
- 「冷氣太冷了」「好熱」→ `adjust=up`／`adjust=down`，不用填 amount、不要問要幾度；使用者補上房間後就直接調
- 查詢狀態：「冷氣開著嗎」「客廳有哪些電器開著」→ `home_device_status`
- 全部關閉：「出門了，全部關掉」→ `home_all_off`（agent 會先顯示確認卡，使用者同意後才執行）
- 想看監視器畫面（「幫我看看客廳」）不是這個技能，請見 `ui-navigation`。

## 工具

- `home_device_set(device, room?, power?, value?, adjust?, amount?, mode?)`：`confirm: false`。這是使用者明確下達、可以再改回來的單一操作，依 SPEC §5 不需要確認。
  - 「把客廳冷氣開到 26 度」→ `{room: "客廳", device: "冷氣", value: 26}`（調數值會自動開機）
  - 「冷氣切成除濕」→ `{device: "冷氣", mode: "dry"}`；房間不明且有多台時，工具會回錯誤，請問使用者是哪個房間。
  - 「關掉臥室的燈」→ `{room: "臥室", device: "燈", power: false}`
- `home_device_status(room?, device?)`：回傳 `info` 卡，列出設備狀態（含 id）。
- `home_all_off()`：`confirm: true`，回傳 `info` 卡，逐台列出結果。

可控制的設備（預設清單）：客廳冷氣／燈／電視、臥室冷氣／燈／電風扇、儲藏室除濕機。

## 誠實回報（非常重要）

- `device` 卡的 `confirmed` 只有在設備真的回報成功時才是 `true`。
- `confirmed: false`（例如儲藏室除濕機，模擬「只送不回」的設備）時，只能說「指令已送出，但設備沒有回報」，
  **不可以**說「已設定完成」「已經關掉了」。
- `home_all_off` 若有設備未確認，結果標題會是「關閉指令已送出」，請照實轉述哪幾台未確認。

## 回答風格

- 一句話：「好的，客廳冷氣開到 26 度，冷房模式。」
- 數值超出範圍時工具會回錯誤（例如冷氣只能 16–30°C），請轉告使用者範圍。

## 設定

- 設備清單：技能內建 `devices.json`；若 `$JOBS_DATA_DIR/devices.json` 存在則以它為準（方便各家自訂而不改 repo）。
- 設備狀態與未確認的指令記錄在 `$JOBS_DATA_DIR/state.json`。
