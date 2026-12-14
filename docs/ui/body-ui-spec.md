# 腹部螢幕全域 AI 互動層 — 開發規格

> 由 `Ssun_JOBS_Global_AI_UIUX_V2.pdf` 重整而來；評判與重整理由見 [`body-ui-review.md`](body-ui-review.md)（該文寫於舊架構，設計分析仍適用）。
> 選稿截圖：[`mockups/`](mockups/)（檔名對應下表 UI 編號）。
> 實作：[`web-ui/`](../../web-ui/)（`role=body`）。通訊格式以 [`docs/protocol.md`](../protocol.md) 為準，本文件的欄位名稱與之一致。
> 標示 **〔建議〕** 的項目是報告未定義、由本文件補上的預設值，可再調整。

---

## 0. 硬性規則（來自報告，不可違反）

1. **R1 不假裝成功**：完成類卡片（`quick_done`、`device`）只能由 agent 依工具／設備回傳產生；web-ui 永不自行推論成功。設備沒回傳時 agent 送 `device.confirmed = false`，畫面顯示「指令已送出」，**不得**出現綠勾與「設定完成」。
2. **R2 不假裝進度**：`working.progress` 為 `null` 時只能顯示不確定動畫（UI-12A），不得顯示百分比或進度條。
3. **R3 預設安全**：確認畫面的取消、逾時、斷線 ＝ 不執行（逾時由 agent 判定；web-ui 只顯示倒數，倒數到 0 停用「確認」鈕）。
4. **R4 失敗要可行動**：失敗卡一定附原因與至少一個動作（`retry`／`cancel`）；agent 沒給動作時 web-ui 補「取消」。
5. **R5 語音優先、觸控備援**：所有需要決定的狀態都有可點按鈕；按鈕送 `ui_action` 語意動作，不送座標。
6. **R6 不搶畫面**：底層是功能頁時，對話層使用浮動模式（UI-13），只有明確要求才切頁。
7. **R7 不催促**：等待追問（UI-11）時不主動發問、不發聲。
8. **R8 畫面是快照的純函式**：web-ui 不自行推論對話狀態、不自行收起對話層、不自行切換底層；一切等 agent 推送新的 `UiSnapshot`。

---

## 1. 兩層模型

```
┌──────────────────── StatusBar（常駐）────────────────────┐
│ [‹] Ssun        時間  麥克風?  連線  [電量]        ⚙ 設定 │
├─────────────────────────────────────────────────────────┤
│  底層 snapshot.base（對話結束後一直都在）                  │
│    standby        — UI-02 待機（大時鐘＋天氣 status.weather）│
│    home           — UI-01 主畫面（四宮格）                  │
│    app + app_id   — 功能頁（camera 雲監視器、drive、docs、  │
│                     home_butler、settings 個人設定）         │
│                                                         │
│  對話層 snapshot.conversation（疊在底層之上）              │
│    presentation = expanded（全螢幕，蓋住底層）             │
│                 | compact （底部浮動條，UI-13）            │
│                 | hidden                                 │
└─────────────────────────────────────────────────────────┘
```

**呈現模式由 agent 決定**（`conversation.presentation`），規則（docs/protocol.md §4）：

| 底層 | 對話層呈現 |
|---|---|
| `standby`、`home` | `expanded` |
| `app` | `compact`；例外：`confirming` 與 `info` 卡改用 `expanded`（決策與長資訊不該擠在浮動條） |

「返回原畫面」＝ agent 把 phase 設為 `idle`（或 presentation 設為 `hidden`），底層不變。

**狀態列**：連線圖示代表「與 agent（大腦）的連線」，不是 Wi-Fi 訊號；`model_online = false` 時轉為琥珀色並顯示「模型離線」。電量用 Battery Status API，瀏覽器不支援（Safari、Firefox）時不顯示。功能頁時品牌左側出現返回鈕（送 `go_home`）。齒輪先做成快捷選單：文字輸入、主畫面、待機（系統設定尚未開放）。

---

## 2. 狀態機（由 agent 執行）

### 2.1 對話階段（`conversation.phase`）

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> listening: 喚醒（語音／觸控 wake）
  listening --> thinking: 說完（audio_end vad）
  listening --> idle: 沒聽到（逾時）／取消
  thinking --> responding: 直接回答
  thinking --> working: 需執行任務
  thinking --> confirming: 需授權
  confirming --> working: confirm
  confirming --> follow_up: reject／逾時（不執行）
  working --> responding: 成功（帶結果卡）
  working --> error: 失敗
  error --> working: retry
  error --> follow_up: cancel
  responding --> follow_up: 播放完畢（playback_done）
  responding --> listening: 使用者打斷（wake）
  follow_up --> listening: 再次開口
  follow_up --> idle: 結束／逾時
```

另有 web-ui 自行判斷的 **離線**（與 agent 斷線超過 3 秒），優先於一切 phase：只顯示快取的底層與離線標示，不顯示快取的對話層。

### 2.2 報告畫面對照

| UI | 名稱 | phase | `card.kind` | 截圖 |
|---|---|---|---|---|
| UI-02 | 待機 | `idle`（底層 `standby`） | — | [png](mockups/ui-02-standby.png) |
| UI-01 | 主畫面 | `idle`（底層 `home`） | — | [png](mockups/ui-01-home.png) |
| UI-03 | 聆聽中 | `listening` | —（字幕 `transcript`） | [png](mockups/ui-03-listening.png) |
| UI-04 | 思考中 | `thinking` | —（字幕 `transcript`＝原指令） | [png](mockups/ui-04-thinking.png) |
| UI-05 | 沉浸式回答 | `responding` | `speech` | [png](mockups/ui-05-immersive.png) |
| UI-06 | 資訊式回答 | `responding` | `weather`／`info` | [png](mockups/ui-06-info.png) |
| UI-07 | 簡短任務完成 | `responding` | `quick_done` | [png](mockups/ui-07-quick-done.png) |
| UI-08 | 功能式任務完成 | `responding` | `device` | [png](mockups/ui-08-device-done.png) |
| UI-09 | 等待確認 | `confirming` | `confirm` | [png](mockups/ui-09-confirm.png) |
| UI-10 | 任務失敗 | `error` | `error` | [png](mockups/ui-10-error.png) |
| UI-11 | 等待繼續對話 | `follow_up` | — | [png](mockups/ui-11-follow-up.png) |
| UI-12A | 簡易任務執行 | `working` | `working`，`progress = null` | [png](mockups/ui-12a-working.png) |
| UI-12B | 長時間任務執行 | `working` | `working`，`progress = 0~1` | [png](mockups/ui-12b-progress.png) |
| UI-13 | 浮動式對話 | 任一 phase，`presentation = compact` | 任一 | [png](mockups/ui-13-overlay.png) |

web-ui 的對應規則（`web-ui/src/view/model.ts`）：**有卡片時以卡片種類為準**；沒有卡片時依 phase（listening／thinking／follow_up）；需要卡片的 phase（responding／confirming／working／error）卻沒有卡片時只顯示對應的光球，不編造文字。

### 2.3 報告未定義、本規格補上的狀態

| 狀態 | 畫面 | 誰負責 |
|---|---|---|
| 離線（與 agent 斷線） | 狀態列紅色「離線・重新連線中」；待機顯示快取的時鐘／天氣與「離線中・顯示上次的資料」；不顯示快取的對話層 | web-ui |
| 模型離線 | `status.model_online = false` → 狀態列琥珀色「模型離線」 | agent 提供、web-ui 顯示 |
| 沒聽清楚 | `responding` + `speech`「我沒聽清楚，可以再說一次嗎？」→ `follow_up` | agent |
| 麥克風／鏡頭不可用 | 無 HTTPS、權限被拒 → 頂部提示條＋狀態列麥克風斜線圖示；仍可用觸控與文字輸入 | web-ui |
| 自動播放被擋 | 提示「點一下螢幕以啟用聲音」，仍送 `playback_done` | web-ui |
| 說話中（TTS） | `responding` 時光球律動；點光球＝`wake`（打斷，由 agent 處理） | 兩者 |
| 浮動模式下的聆聽／執行／失敗 | 浮動條：左光球（依 phase 變體）、中主訊息＋次訊息、右數值或動作鈕；失敗與確認不顯示收起鈕 | web-ui |
| 休眠 | 協定尚未定義 `sleeping`〔待定〕 | agent |
| 背景任務膠囊 | 協定尚未提供底層為 home/app 時的背景任務資訊〔待定〕 | agent |

---

## 3. 版面與元件

### 3.1 尺寸系統

選稿為 1150×800（約 10:7）橫向。web-ui 以 `--u` ＝ 選稿高度的 1/100（選稿上 8px）為唯一尺寸單位，用 `#root` 的 container query 單位計算（橫向 `min(1cqh, 寬/143.75)`），所有元件 `calc(N * var(--u))`，N ＝ 選稿像素 ÷ 8。
直向（手機）改以寬度為準，左右排列的卡片改為上下排列，主畫面四宮格改為 4 列。

```
┌ StatusBar  高 19u ──────────────────────────────────┐
│ Headline   （我在聽…／思考中…／正在處理…）  13u 字    │  ← 有卡片時省略
│ Hero 區    光球 或 結果卡                             │
│ Footer     字幕膠囊（高 19u、字 9u）/ 動作列 / 進度    │
└────────────────────────────────────────────────────┘
左右邊距 5u；卡片圓角 5u；膠囊全圓角
```

### 3.2 各畫面的區塊組成

| 畫面 | Headline | Hero | Footer |
|---|---|---|---|
| `listening` | 我在聽… | 光球（波紋隨麥克風音量 `--mic-level`） | `transcript` 字幕膠囊 |
| `thinking` | 思考中… | 光球（內部波浪擺動） | `transcript` 字幕膠囊（原指令） |
| `working`（progress=null） | 正在處理… | 光球內轉圈圖示 | 文件圖示＋`title`；`step` 與取消鈕（`cancellable`）在下方小字 |
| `working`（有 progress） | — | 卡片：報告圖示＋`title`、小光球＋大百分比、進度條、筆圖示＋`step` 膠囊；右上取消鈕（`cancellable`） | — |
| `speech` | — | 大光球（說話律動，可點＝打斷） | 大字回答膠囊 `text` |
| `weather` | — | 天氣卡：`location・day_label`、`temp_c`、天氣插圖＋`condition`、降雨／風速／濕度（有值才顯示） | 小光球＋`summary` |
| `info` | — | 資訊卡：`title`、`body`、`items` | 小光球＋`summary` |
| `quick_done` | 勾勾光球＋`title` | — | 圖示（`icon`）｜`value`＋日曆圖示 `caption` |
| `device` | — | 設備卡：`device_icon` 插圖｜房屋圖示＋`room device`、`value unit`、`attrs` | 小光球＋（`confirmed` ? 綠勾「設定完成」 : 送出圖示「指令已送出」） |
| `confirm` | — | 問號光球疊在卡片上緣；卡片：`icon` 插圖｜`question`、`detail` | `confirm_label`／`cancel_label` 兩顆按鈕＋倒數「N 秒後未回應將自動取消」 |
| `error` | — | 警示光球疊在卡片上緣；卡片：斷線插圖｜`title`、`reason` | `actions`：重新嘗試／取消 |
| `follow_up` | — | 光球（呼吸，可點＝`wake`） | 「我在這裡」＋聲波「可以繼續說」 |

### 3.3 浮動模式（compact，UI-13）

- 底部浮動條，高約 27u，左右下邊距 3u：左小光球（可點＝`wake`）｜主訊息＋次訊息｜主數值或動作按鈕。
- `device`：主訊息 `summary`、次訊息「✓ 設定完成」或「指令已送出」、右側設備圖示＋`value unit`。
- `error`／`confirm`：右側放動作按鈕；不顯示收起鈕。其他狀態右上有 × 收起（送 `dismiss`）。
- 底層功能內容繼續播放、不暫停。自動收起時間由 agent 決定（web-ui 不自行計時收起）。

### 3.4 元件樹（`web-ui/src/`）

```
App（?role / ?demo）
├─ BodyApp                    腹部螢幕外殼
│  ├─ StatusBar               品牌、時鐘、連線、電量、齒輪開啟獨立設定頁
│  ├─ BaseLayer               standby / home / app（CameraPage 顯示鏡頭預覽或佔位客廳）
│  │  └─ SettingsPage         個人資訊、語音喚醒、系統提示詞、關聯帳號管理、程式資訊與免責聲明
│  ├─ ConversationLayer       Expanded / Compact，依 Screen 組裝
│  │  ├─ Orb                  variant: idle|listening|thinking|working|speaking|follow_up|success|question|warning|offline
│  │  ├─ CaptionPill          字幕／回答膠囊
│  │  ├─ cards                WeatherCardView / InfoCardView / QuickDoneCardView / DeviceCardView /
│  │  │                       ConfirmCardView / ErrorCardView / ProgressCardView
│  │  └─ ConfirmActions / ErrorActions   → ui_action
│  └─ TextInputSheet          左下角常駐打字鍵可展開／縮小，保留草稿，送 user_text
├─ FaceApp                    頭部螢幕（佔位眼睛）
└─ DemoPanel                  ?demo=1
view/model.ts  toAppView(snapshot, link, offline) → { base, layer: { presentation, screen, key } | null, … }
```

### 3.5 觸控 → `ui_action`

| 觸控 | action | 附帶 |
|---|---|---|
| 前景喚醒詞與聲紋通過（若沒有聲紋，僅檢查喚醒詞） | `wake` | 見 protocol.md §5.3 |
| 跟我說話、說話中／等待中的光球、浮動條光球 | `wake` | — |
| 主畫面四宮格 | `open_app` | `app_id`：`camera`／`drive`／`docs`／`home_butler` |
| 待機時鐘或空白處、功能頁左上角返回 | `go_home` | — |
| 右上角設定 | `open_app` | `app_id` 為 `settings` |
| 清單點 Ssun 或閒置 60 秒 | `go_standby` | — |
| 確認卡 確認／取消 | `confirm`／`reject` | `request_id` |
| 失敗卡 重新嘗試／取消 | `retry`／`cancel` | `request_id`（卡片有才帶） |
| 執行中 取消 | `cancel` | `request_id` |
| 浮動條 × | `dismiss` | — |

---

## 4. 卡片資料結構

完整定義見 [`docs/protocol.md` §4](../protocol.md)；web-ui 的 TypeScript 鏡像在 `web-ui/src/protocol/types.ts`。

| kind | 欄位 | UI |
|---|---|---|
| `speech` | `text` | UI-05 |
| `weather` | `location`, `day_label`, `temp_c`, `condition`, `icon`, `rain_pct?`, `wind_kmh?`, `humidity_pct?`, `summary` | UI-06 |
| `info` | `title`, `body`, `items?: [{label, value}]`, `summary?` | UI-06 泛用版 |
| `quick_done` | `title`, `value`, `caption?`, `icon`（`alarm`／`check`／`timer`／`reminder`） | UI-07 |
| `device` | `room`, `device`, `device_icon`（`ac`／`light`／`fan`／`tv`／`generic`）, `value`, `unit?`, `attrs?: [{icon, label}]`, `confirmed`, `summary` | UI-08 / UI-13 |
| `confirm` | `request_id`, `question`, `detail?`, `icon?`, `confirm_label`, `cancel_label`, `timeout_s` | UI-09 |
| `working` | `request_id`, `title`, `step`, `progress: number \| null`, `cancellable` | UI-12A / 12B |
| `error` | `request_id?`, `title`, `reason`, `actions: ("retry" \| "cancel")[]` | UI-10 |

**圖示**：一律為語意名稱，由 web-ui 的 `src/ui/icons.tsx` 對應。目前支援：
天氣 `sunny` `partly_cloudy` `cloudy` `rain` `thunder` `snow` `fog`；完成 `alarm` `check` `timer` `reminder`；
設備 `ac` `light` `fan` `tv` `generic`；屬性 `snowflake` `fan` `thermometer` `power`…；確認 `home_power`（家電群組插圖）、`lock` `trash`…。未知名稱顯示通用圖示。agent 不送 SVG 或圖片網址。

---

## 5. 視覺設計 Token（自選稿萃取，近似值；實作於 `web-ui/src/styles/tokens.css`）

```css
:root {
  --bg-top: #eef4fc;  --bg-bottom: #d6e6f8;  --bg-glow-warm: #fbe6d6;   /* 淡藍漸層＋左上暖光 */
  --text-strong: #1e2a3c;  --text-body: #2f3f55;
  --text-muted: #4f6077;   /* 已較選稿加深，符合 4.5:1 */
  --accent: #3b82e6;  --success: #3aa85c;  --warning: #f2b32a;  --danger: #e5484d;
  --orb-blue: #6aaaf2;  --orb-cyan: #7fd8f4;  --orb-violet: #c9a6ff;  --orb-pink: #f2b8ea;
  --glass-bg: rgb(255 255 255 / 0.6);  --glass-border: rgb(255 255 255 / 0.92);  --glass-blur: 18px;
  --glass-fallback: rgb(245 249 255 / 0.94);   /* 不支援 backdrop-filter 時 */
  --font: "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif;   /* 系統字型，不下載 */
}
```

字級（以 u 計）：待機時鐘 34、主數值（26°C、72%）26–27、Headline 13、字幕 9、卡片標題 6.5–8、標籤 3.8–4.8、狀態列 5.6。遠距離閱讀一律 700 以上字重。

**光球**：純 CSS——玻璃球（徑向漸層＋內外陰影＋高光）、內部太極式 S 形藍色波浪（模糊）、粉紫光暈、背後 4 圈扁平同心橢圓波紋。不用影片或大圖（PWA 離線、省電）。

| 變體 | 動畫 |
|---|---|
| `listening` | 波紋向外擴散；球體與波紋大小隨麥克風音量 `--mic-level` |
| `thinking` | 內部波浪快速擺動、光暈游移、波紋閃爍 |
| `speaking` | 球體律動、波紋擴散 |
| `follow_up`／`idle`／`question` | 呼吸（約 3 s，±2.5%） |
| `working` | 球內轉圈圖示 |
| `success` | 彈出＋綠勾；`warning` 琥珀色球＋驚嘆號 |
| 狀態切換 | 淡入＋由下往上 1.5u（0.3 s）；只有畫面種類改變時重播，字幕／進度更新不重播 |
| 一律 | 遵守 `prefers-reduced-motion`，停用持續動畫 |

---

## 6. 時間參數

| 參數 | 預設 | 誰負責 |
|---|---|---|
| UI-11 等待追問逾時 | 〔建議〕8 s | agent |
| UI-07／UI-08 完成卡停留後進入 `follow_up` | 〔建議〕3 s（或 TTS 播完 `playback_done`） | agent |
| UI-13 浮動條自動收起 | 〔建議〕4 s；失敗不自動收起 | agent |
| UI-09 確認逾時 | `confirm.timeout_s` | agent 判定；web-ui 只顯示倒數 |
| 應用程式清單無操作回待機 | 60 s，對話、播放或斷線時暫停，離開清單即取消 | web-ui 送 `go_standby`，agent 回推快照 |
| 斷線顯示離線的寬限 | 3 s | web-ui |
| 心跳 `ping` | 15 s；35 s 無訊息即重連 | web-ui |
| 重連退避 | 0.5 s 起 ×2，上限 15 s，±20% 抖動 | web-ui |
| 語音 VAD | 開口後靜音 800 ms 結束；單段上限 15 s | web-ui |

所有會改變畫面的逾時都由 agent 決定並推送新快照；web-ui 計時只用於顯示（倒數）與連線管理，避免兩邊各自倒數不同步。

---

## 7. 驗收清單

- [x] `?demo=1` 不需 agent 可逐一切換 14 張選稿畫面並播放情境 A–D。
- [x] 同一張設備卡在底層為 `app:camera` 且 `presentation = compact` 時以浮動條呈現。
- [x] `device.confirmed = false` 時畫面不出現綠勾與「設定完成」（R1，有單元測試）。
- [x] `working.progress = null` 時畫面不出現任何百分比或進度條（R2，有單元測試）。
- [x] 確認卡倒數到 0 停用「確認」；斷線時不顯示確認卡（R3）。
- [x] 失敗卡至少有一個可點動作（R4）；所有按鈕送 `ui_action`，不送座標（R5）。
- [x] 斷線 3 秒後顯示離線狀態與快取資料；重連後恢復最新快照。
- [ ] 在 1024×768、1280×800、2000×1200、手機直向逐張比對選稿，版面不溢出、文字不截斷（需人工視覺 QA）。
- [ ] 副標文字對比 ≥ 4.5:1（已加深，待量測）；`prefers-reduced-motion` 下無持續動畫。
- [ ] 關閉 `backdrop-filter` 後外觀仍可接受（降級）。
- [ ] 真實裝置驗證麥克風／鏡頭擷取與 HTTPS 憑證流程。

---

## 8. 與選稿的已知差異

- 光球為 CSS 近似：選稿的 3D 玻璃折射與細緻 S 形波浪只能近似。
- 選稿的設備插圖（冷氣、家電群組）以簡化 SVG 重繪；失敗卡（UI-10）因協定 `error` 卡沒有設備圖示，改用通用「斷線」插圖。
- UI-12B 選稿的步驟膠囊在卡片外，實作放在卡片內底部（較緊湊，可再調）。
- 雲監視器頁沒有真實監視器串流來源；agent 開啟鏡頭擷取時顯示本機鏡頭預覽，否則顯示 CSS 佔位客廳。
- 狀態列在功能頁多一個返回鈕（選稿未畫，但沒有它就無法以觸控回主畫面）。
- 確認卡多了倒數提示文字（R3 要求可見的逾時）。
