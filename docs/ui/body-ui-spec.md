# body-app 全域 AI 互動層 — 開發規格

> 由 `Ssun_JOBS_Global_AI_UIUX_V2.pdf` 重整而來；評判與重整理由見 [`body-ui-review.md`](body-ui-review.md)。
> 選稿截圖：[`mockups/`](mockups/)（檔名對應下表 UI 編號）。
> 適用：`body-app/`（平板，腹部螢幕）。標示 **〔建議〕** 的項目是報告未定義、由本文件補上的預設值，可再調整。

---

## 0. 硬性規則（來自報告，不可違反）

1. **R1 不假裝成功**：完成類卡片（`done`、`device`）只能由 core 依工具／設備回傳產生；前端永不自行推論成功。設備沒回傳時顯示「指令已送出」（`device.confirmed = false`）。
2. **R2 不假裝進度**：`progress` 為 `null` 時只能顯示不確定動畫（UI-12A），不得顯示百分比或進度條。
3. **R3 預設安全**：確認畫面的取消、逾時、斷線 ＝ 不執行。
4. **R4 失敗要可行動**：失敗卡一定附原因與至少一個動作（重試／取消）。
5. **R5 語音優先、觸控備援**：所有需要決定的狀態都有可點按鈕；按鈕送出語意動作，不送座標。
6. **R6 不搶畫面**：底層是功能頁時，對話層使用浮動模式（UI-13），只有明確要求才切頁。
7. **R7 不催促**：等待追問（UI-11）時不主動發問、不發聲。

---

## 1. 兩層模型

```
┌──────────────────── StatusBar（常駐）────────────────────┐
│ 品牌 Ssun        時間  連線狀態  [電量*]          ⚙ 設定 │
├─────────────────────────────────────────────────────────┤
│  BaseLayer（底層，對話結束後一直都在）                     │
│    standby  — UI-02 待機（大時鐘＋天氣）                   │
│    home     — UI-01 主畫面（四宮格）                       │
│    app:<id> — 功能頁（監視器、雲端硬碟…，本規格不含內容）    │
│                                                         │
│  ConversationLayer（對話層，疊在底層之上）                 │
│    presentation = expanded（全螢幕，蓋住底層）             │
│                 | compact （底部浮動條，UI-13）            │
│                 | hidden                                 │
└─────────────────────────────────────────────────────────┘
* 電量只在低電量／未充電時顯示〔建議〕
```

**呈現模式規則**

| 底層 | 對話層呈現 |
|---|---|
| `standby`、`home` | `expanded` |
| `app:*` | `compact`；例外：`confirming`（UI-09）與需要閱讀的 `info` 卡改用 `expanded`〔建議：決策與長資訊不該擠在浮動條〕 |

「返回原畫面」＝ 把對話層設為 `hidden`，底層不變。

---

## 2. 狀態機

### 2.1 對話階段（phase）

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> listening: 喚醒（語音／觸控）
  listening --> thinking: 說完
  listening --> idle: 沒聽到（逾時）／取消
  thinking --> responding: 直接回答
  thinking --> working: 需執行任務
  thinking --> confirming: 需授權
  confirming --> working: 確認
  confirming --> follow_up: 取消／逾時（不執行）
  working --> responding: 完成或失敗（帶結果卡）
  responding --> follow_up: 回應結束
  responding --> listening: 使用者打斷
  follow_up --> listening: 再次開口
  follow_up --> idle: 結束／逾時
  idle --> sleeping: 長時間無互動
  sleeping --> idle: 喚醒
```

另有前端自行判斷的 **`offline`**（與 core 斷線），優先於一切 phase。

### 2.2 報告畫面對照

| UI | 名稱 | phase | 結果卡 `card.kind` | 截圖 |
|---|---|---|---|---|
| UI-02 | 待機 | `idle`（底層 `standby`） | — | [png](mockups/ui-02-standby.png) |
| UI-01 | 主畫面 | `idle`（底層 `home`） | — | [png](mockups/ui-01-home.png) |
| UI-03 | 聆聽中 | `listening` | — | [png](mockups/ui-03-listening.png) |
| UI-04 | 思考中 | `thinking` | — | [png](mockups/ui-04-thinking.png) |
| UI-05 | 沉浸式回答 | `responding` | `message` | [png](mockups/ui-05-immersive.png) |
| UI-06 | 資訊式回答 | `responding` | `info` | [png](mockups/ui-06-info.png) |
| UI-07 | 簡短任務完成 | `responding` | `done` | [png](mockups/ui-07-quick-done.png) |
| UI-08 | 功能式任務完成 | `responding` | `device` | [png](mockups/ui-08-device-done.png) |
| UI-09 | 等待確認 | `confirming` | `confirm` | [png](mockups/ui-09-confirm.png) |
| UI-10 | 任務失敗 | `responding` | `failure` | [png](mockups/ui-10-error.png) |
| UI-11 | 等待繼續對話 | `follow_up` | — | [png](mockups/ui-11-follow-up.png) |
| UI-12A | 簡易任務執行 | `working`，`task.progress = null` | — | [png](mockups/ui-12a-working.png) |
| UI-12B | 長時間任務執行 | `working`，`task.progress = 0~1` | — | [png](mockups/ui-12b-progress.png) |
| UI-13 | 浮動式對話 | 任一 phase，`presentation = compact` | 任一 | [png](mockups/ui-13-overlay.png) |

### 2.3 報告未定義、本規格補上的狀態

| 狀態 | 畫面 | 動作 |
|---|---|---|
| `offline` | 光球灰階、靜止；顯示快取的時間／天氣；狀態列「大腦離線・重新連線中」 | 無（自動重連） |
| 沒聽清楚 | `responding` + `message`「我沒聽清楚，可以再說一次嗎？」→ `follow_up` | 由 core 決定 |
| 麥克風不可用 | 狀態列提示 + 主畫面保留文字／觸控輸入 | 前往設定 |
| 說話中（TTS） | `responding` 時光球隨音量律動；字幕顯示當前句 | 語音或點光球＝打斷 |
| `sleeping` | 畫面調暗至 10–20%，只留時鐘 | 觸控或喚醒詞 |
| 背景任務 | 底層 `home`／`app` 時，狀態列下方出現小型任務膠囊（名稱＋進度或轉圈） | 點擊展開 UI-12 |

---

## 3. 版面與元件

### 3.1 全螢幕（expanded）版面網格

選稿比例約 10:7，橫向。以視窗高度 `vh` 為基準縮放，避免固定像素。

```
┌ StatusBar  高 12vh ─────────────────────────────────┐
│ Headline   （聆聽／思考／完成標題）  約 12vh          │  ← 有卡片時省略
│ Hero 區    光球 或 結果卡           約 46–52vh       │
│ Footer     字幕膠囊 / 動作列 / 進度  約 18vh          │
└────────────────────────────────────────────────────┘
左右安全邊距 4vw；卡片圓角 4vh；膠囊全圓角
```

### 3.2 各 phase 的區塊組成

| phase | Headline | Hero | Footer |
|---|---|---|---|
| `listening` | 我在聽… | 光球（波紋隨麥克風音量） | 即時辨識字幕膠囊（partial 以較淡顏色） |
| `thinking` | 思考中… | 光球（緩慢旋轉） | 最終辨識字幕膠囊（原指令） |
| `working`（無進度） | 正在處理… | 光球內轉圈圖示 | 圖示＋目前工作描述 |
| `working`（有進度） | — | 卡片：標題＋大百分比＋光球（小） | 進度條＋目前步驟 |
| `responding/message` | — | 光球（說話律動） | 大字回答膠囊 |
| `responding/info` | — | 資訊卡 | 小光球＋一句話摘要 |
| `responding/done` | 完成標題 | 勾勾光球 | 圖示＋核心數值卡 |
| `responding/device` | — | 設備卡（名稱、主值、模式） | 小光球＋「設定完成」或「指令已送出」 |
| `responding/failure` | — | 警示光球＋失敗卡（設備圖、原因、副問句） | 動作列：重新嘗試／取消 |
| `confirming` | — | 問號光球＋確認卡（圖示、問句） | 動作列：確認／取消 |
| `follow_up` | — | 光球（靜態呼吸） | 「我在這裡」＋「可以繼續說」 |

### 3.3 浮動模式（compact）

- 底部浮動條，高約 22vh，左：小光球；中：主訊息＋次訊息（如 ✓ 設定完成）；右：主數值或動作按鈕。
- 底層功能內容繼續播放、不暫停。
- 成功／資訊在顯示後自動收起（§6）；`failure` 不自動收起，直到使用者處理或逾時。

### 3.4 建議元件樹（`body-app/src/`）

```
App
├─ StatusBar            品牌、時鐘、ConnectionIndicator、BatteryIndicator?、SettingsButton
├─ BaseLayer
│  ├─ StandbyView       大時鐘、日期、天氣膠囊（快取）
│  ├─ HomeView          四宮格 AppTile × 4
│  └─ AppView           功能頁佔位（依 app id）
├─ ConversationLayer    依 phase + presentation 組裝下列元件
│  ├─ Orb               variant: idle|listening|thinking|working|speaking|success|question|warning|offline；level(0~1) 音量
│  ├─ Headline
│  ├─ CaptionPill       text、icon?、tone: partial|final|answer
│  ├─ ResultCard        依 card.kind 分派：InfoCard / DoneCard / DeviceCard / FailureCard / ConfirmCard
│  ├─ ProgressBlock     progress、step
│  └─ ActionBar         actions[] → 送 ui_action
├─ TaskPill             背景任務膠囊
└─ (hooks) useConversationView(snapshot, base) → 決定 presentation 與要渲染的區塊
```

- `useJarvis`、`useWakeLock` 已在 `@jarvis/web-shared`。`Orb` 與 `useConversationView` 若臉部也要用，放 `web-shared`。
- `ResultCard` 用 `kind` 做註冊表（`Record<CardKind, Component>`），新增卡片類型不必改外殼。`info` 卡再以 `info.template`（`weather`、`generic`…）分派。

---

## 4. 卡片資料結構（前端渲染所需）

以 TypeScript 表示，正式版本應由 `protocol/` 產生（見 §7）。

```ts
type CardKind = "message" | "info" | "done" | "device" | "failure" | "confirm";

interface MessageCard { kind: "message"; text: string }                 // UI-05

interface InfoCard {                                                     // UI-06
  kind: "info";
  template: "weather" | "generic";
  title: string;                 // 「高雄・明日天氣」
  icon?: string;                 // 圖示 key，例 "location"
  primary: string;               // 「26℃」
  secondary?: string;            // 「晴時多雲」
  visual?: string;               // 天氣圖 key，例 "partly_cloudy"
  stats?: { icon: string; label: string; value: string }[]; // 降雨機率 10% …
  summary?: string;              // 「明天天氣不錯，適合外出。」
}

interface DoneCard {                                                     // UI-07
  kind: "done";
  title: string;                 // 「鬧鐘已設定」
  icon: string;                  // "alarm"
  primary: string;               // 「07:00」
  secondary?: string;            // 「明天早上」
}

interface DeviceCard {                                                   // UI-08 / UI-13
  kind: "device";
  device: { id: string; name: string; type: string };  // 客廳冷氣 / "air_conditioner"
  primary: string;               // 「26℃」
  attributes?: { icon: string; label: string }[];     // 冷房模式、自動風量
  confirmed: boolean;            // true → 「設定完成」✓；false → 「指令已送出」（R1）
}

interface FailureCard {                                                  // UI-10
  kind: "failure";
  icon?: string;                 // 設備或錯誤圖示
  title: string;                 // 「冷氣暫時無法連線」
  question?: string;             // 「要再試一次嗎？」
  actions: UiAction[];           // 至少一個（R4）
}

interface ConfirmCard {                                                  // UI-09
  kind: "confirm";
  icon?: string;
  question: string;              // 「確定要關閉所有家電嗎？」
  actions: UiAction[];           // confirm + cancel
  expires_at: string;            // ISO 時間；到期＝取消（R3）
}

interface UiAction {
  id: "confirm" | "cancel" | "retry" | "dismiss" | string;
  label: string;                 // 「確認」「重新嘗試」
  style: "primary" | "secondary";
}

interface Task {                                                         // UI-12A / 12B
  id: string;
  title: string;                 // 「正在製作研究報告」
  step?: string;                 // 「正在撰寫報告內容」
  icon?: string;                 // "document"
  progress: number | null;       // null → 12A（R2）；0~1 → 12B
  cancellable: boolean;
  background: boolean;           // 可否回首頁背景執行
}
```

**圖示**：以字串 key 指向前端圖示庫（例：`alarm`、`air_conditioner`、`document`、`location`、`rain`、`wind`、`humidity`）。core 不送 SVG 或圖片網址。

---

## 5. 視覺設計 Token（自選稿萃取，近似值）

```css
:root {
  /* 背景：淡藍漸層＋柔光 */
  --bg-top: #eef4fc;
  --bg-bottom: #d9e8f8;
  --bg-glow-warm: #fbe9dc;           /* 左上暖色光暈 */

  /* 文字 */
  --text-strong: #1e2a3c;            /* 主標、數值（深藍黑） */
  --text-body: #3a4a60;
  --text-muted: #5b6b80;             /* 副標；需驗證對比 ≥ 4.5:1，選稿的淺灰偏淡 */

  /* 語意色 */
  --accent: #3b82e6;                 /* 藍：主要、進度條 */
  --accent-soft: #cfe2fb;
  --success: #3aa85c;
  --warning: #f2b32a;
  --danger: #e5484d;
  --orb-1: #8fc6ff; --orb-2: #c7a8ff; --orb-3: #7de0f0;  /* 光球漸層 */

  /* 毛玻璃 */
  --glass-bg: rgb(255 255 255 / 0.62);
  --glass-border: rgb(255 255 255 / 0.85);
  --glass-blur: 18px;
  --glass-shadow: 0 1.2vh 3vh rgb(40 80 140 / 0.14);
  --glass-fallback: rgb(245 249 255 / 0.94); /* 不支援／效能不足時不用 blur */

  /* 形狀 */
  --radius-card: 4vh;
  --radius-pill: 999px;

  /* 字型：Noto Sans TC；遠距離閱讀一律 700 以上 */
  --font: "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif;
  --fs-hero: clamp(64px, 22vh, 220px);   /* 待機大時鐘、26℃、72% */
  --fs-headline: clamp(32px, 10vh, 96px); /* 我在聽…、鬧鐘已設定 */
  --fs-caption: clamp(24px, 7vh, 64px);   /* 字幕膠囊 */
  --fs-label: clamp(16px, 3.6vh, 32px);   /* 降雨機率、冷房模式 */
  --fs-status: clamp(14px, 4vh, 36px);    /* 狀態列 */
}
```

**動態**

| 元件 | 動畫 | 備註 |
|---|---|---|
| Orb `listening` | 同心波紋向外擴散，振幅 = 麥克風音量 | 音量來自前端擷取或 core 回傳 |
| Orb `thinking` | 內部漩渦緩慢旋轉（~4s/圈） | |
| Orb `speaking` | 縮放律動隨 TTS 音量 | |
| Orb `follow_up` | 呼吸（~3s 週期，縮放 ±3%） | |
| 狀態切換 | 交叉淡入 200–300ms；卡片由下往上 12px 進場 | |
| 一律 | 遵守 `prefers-reduced-motion`，降為淡入淡出 | |

光球建議用 CSS 漸層＋`filter: blur` 疊層或 Canvas 實作；不要用影片／大圖，PWA 要可離線且省電。

---

## 6. 時間參數〔建議，全部做成設定值〕

| 參數 | 預設 | 用途 |
|---|---|---|
| `followUpWindowMs` | 8000 | UI-11 等待追問的時間，逾時回到底層 |
| `doneDisplayMs` | 3000 | UI-07 / UI-08 完成卡停留後進入 `follow_up` |
| `compactAutoCollapseMs` | 4000 | UI-13 浮動條成功／資訊自動收起 |
| `confirmTimeoutMs` | 15000 | UI-09 逾時＝取消（由 core 的 `expires_at` 決定，前端只顯示倒數） |
| `homeIdleToStandbyMs` | 60000 | 主畫面無操作回待機 |
| `sleepAfterMs` | 600000 | 無互動進入休眠 |
| `offlineGraceMs` | 3000 | 斷線超過此時間才顯示離線，避免閃爍 |

`follow_up`、`confirming` 的逾時**由 core 決定並推播狀態**；前端計時只用於顯示，避免兩邊各自倒數不同步。

---

## 7. 需要的協定擴充（提案，尚未實作）

> 依專案規範，修改 `protocol/` 前須先經你同意。以下為最小必要變更，版本 `PROTOCOL_VERSION` 1 → 2。

**`RobotState` 新增**：`working`、`confirming`、`follow_up`（`speaking` 對應本文的 `responding`，保留原名即可）。

**`RobotSnapshot` 新增欄位**

| 欄位 | 型別 | 用途 |
|---|---|---|
| `transcript` | `{ text: str, final: bool } \| None` | UI-03 即時字幕、UI-04 原指令 |
| `card` | 上述 Card 聯集 `\| None` | UI-05~10 |
| `task` | `Task \| None` | UI-12A/B、背景任務膠囊 |
| `phase_expires_at` | `datetime \| None` | `follow_up`、`confirming` 逾時顯示 |

**客戶端 → core 新增訊息**

```python
class UiActionMessage(_Base):
    type: Literal["ui_action"] = "ui_action"
    action: str                 # "confirm" | "cancel" | "retry" | "dismiss" | "open_app" | "wake"
    ref: str | None = None      # 對應的 card / task id
    value: str | None = None    # 例如 open_app 的 app id
```

**不放進協定的**：底層（`standby`/`home`/`app`）是每台裝置自己的導覽狀態，由前端管理；只有「AI 要求切換功能」時，core 才在快照中帶 `requested_app`〔之後再定〕。

---

## 8. 驗收清單

- [ ] 用假快照（不需後端）能逐一切換並截圖出 14 張選稿的對應畫面，視覺與 `mockups/` 一致。
- [ ] 同一快照在底層為 `app:monitor` 時，自動改用浮動模式；`confirming` 例外使用全螢幕。
- [ ] `device.confirmed = false` 時畫面不出現綠勾與「設定完成」（R1）。
- [ ] `task.progress = null` 時畫面不出現任何百分比或進度條（R2）。
- [ ] 確認畫面逾時、斷線、按取消，皆不送出 `confirm`（R3）。
- [ ] 失敗卡至少有一個可點動作（R4）；所有按鈕送 `ui_action`，不送座標（R5）。
- [ ] 斷線 3 秒後顯示離線狀態與快取資料；重連後恢復最新快照。
- [ ] 在 1280×800、1024×768、2000×1200 三種解析度下版面不溢出、文字不截斷。
- [ ] 副標文字對比 ≥ 4.5:1；`prefers-reduced-motion` 下無持續動畫。
- [ ] 關閉 `backdrop-filter` 後外觀仍可接受（降級）。

---

## 9. 建議開發順序

1. **Token 與外殼**：`StatusBar`、背景、`BaseLayer`（Standby / Home），接上現有 `useJarvis`。
2. **假資料展示頁**：`?demo=ui-03` 之類的參數直接注入假快照，不依賴後端；每張選稿一個 demo，作為視覺驗收工具。
3. **Orb 元件**（所有狀態的核心視覺）。
4. **ConversationLayer expanded**：listening / thinking / responding(message) / follow_up。
5. **卡片**：info(weather) → done → device → failure → confirm（含 ActionBar）。
6. **working**：12A / 12B、背景任務膠囊。
7. **compact 浮動模式**（UI-13）。
8. **離線、休眠、沒聽清楚** 等補充狀態。
9. 協定擴充落地後，把假快照換成 core 真實資料。

步驟 1–8 都可先用前端本地型別＋假資料完成；步驟 9 依賴 §7 的協定變更。
