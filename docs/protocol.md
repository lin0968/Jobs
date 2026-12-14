# 通訊協定（web-ui ⇄ agent ⇄ model-server）

> **唯一來源**：Rust crate `agent/crates/jobs-protocol`（serde + schemars）。
> `cargo run -p jobs-protocol --bin export-schema` 產生 `protocol/schema/*.json`，
> web-ui 以 `npm run gen:protocol` 由 JSON Schema 產生 `web-ui/src/protocol/generated.ts`。
> 本文件是人讀版說明；兩者不一致時以 Rust 程式碼為準，並回頭修正本文件。

協定版本：`PROTOCOL_VERSION = 2`。不相容變更時加 1；agent 拒絕版本不符的客戶端（回 `error` 後關閉）。

## 1. 角色與連線

```
web-ui（瀏覽器 / PWA，任何裝置）
   │  WebSocket  ws(s)://<agent>:8000/ws      ← 控制、狀態、音訊上行
   │  HTTP       http(s)://<agent>:8000/api/*  ← 影像上傳、TTS 音檔、查詢
   ▼
agent（Rust，本機程式，0.0.0.0:8000）
   │  HTTP（OpenAI 相容）
   ▼
model-server（Python，預設 127.0.0.1:8001）或任何 OpenAI 相容雲端服務
```

- **畫面完全由 agent 決定**：agent 維護每個客戶端的 `UiSnapshot`，任何變更都整份推送；web-ui 只負責呈現、動畫與收集輸入，不自行推論狀態（例如不得自己顯示「設定完成」）。
- **感測器由 agent 指揮**：agent 送 `capture` 要求開/關麥克風或鏡頭；web-ui 依指令擷取並回傳。
- 所有 JSON 訊息皆為 `{"type": "<snake_case>", ...}` 的 tagged union；欄位一律 snake_case。

## 2. Client → Agent（WebSocket 文字訊息）

| type | 欄位 | 說明 |
|---|---|---|
| `hello` | `protocol: u32`, `role: "body" \| "face" \| "debug"`, `device_id: string`, `capabilities: { mic: bool, camera: bool, speaker: bool, touch: bool }`, `screen?: { width: u32, height: u32 }` | 連線後第一則訊息 |
| `ping` | `t: f64`（ms） | 心跳，每 15 秒 |
| `user_text` | `text: string` | 文字輸入（等同說了這句話） |
| `ui_action` | `action: UiAction`, `request_id?: string`, `app_id?: string` | 觸控產生的**語意動作**（不送座標） |
| `audio_start` | `stream_id: string`, `sample_rate: u32`（16000）, `channels: u8`（1）, `encoding: "pcm_s16le"` | 開始上傳一段語音 |
| `audio_end` | `stream_id: string`, `reason: "vad" \| "manual" \| "timeout"` | 一段語音結束（客戶端 VAD 判定說完） |
| `playback_done` | `utterance_id: string` | TTS 播放完畢（agent 據此進入 follow_up） |

`UiAction` = `"wake" | "cancel" | "confirm" | "reject" | "retry" | "dismiss" | "go_home" | "go_standby" | "open_app"`
（`open_app` 需帶 `app_id`：`camera` 雲監視器、`drive` 雲端硬碟、`docs` 文書處理、`home_butler` 智慧管家、`settings` 個人設定）

**二進位訊息**：`audio_start` 之後、`audio_end` 之前的 binary frame 皆為該 stream 的原始 PCM（s16le, 16 kHz, mono），每塊建議 20–100 ms。一條連線同時只有一個進行中的 stream。

## 3. Agent → Client（WebSocket 文字訊息）

| type | 欄位 | 說明 |
|---|---|---|
| `welcome` | `protocol: u32`, `session_id: string`, `agent_version: string`, `ui: UiSnapshot` | 回應 `hello` |
| `ui` | `ui: UiSnapshot` | 畫面狀態（整份） |
| `pong` | `t: f64` | 回應 `ping`（原值帶回） |
| `capture` | `mic: bool`, `camera: bool`, `camera_interval_ms?: u32` | 要求開關收音/鏡頭；`camera` 為真時依間隔 POST 影格 |
| `play_audio` | `utterance_id: string`, `url: string`, `text: string` | 播放 TTS（`url` 為 agent 上的相對路徑） |
| `stop_audio` | — | 立即停止播放（被打斷時） |
| `error` | `code: string`, `message: string` | 協定或執行錯誤（非 UI 卡片） |

## 4. UiSnapshot

```jsonc
{
  "base": { "kind": "standby" },             // | { "kind": "home" } | { "kind": "app", "app_id": "camera" }
  "conversation": {
    "phase": "idle",                         // 見下表
    "presentation": "hidden",                // "hidden" | "expanded" | "compact"
    "transcript": null,                      // 聆聽/思考時的字幕（使用者說的話）
    "card": null                             // Card | null
  },
  "status": {
    "agent_online": true,
    "model_online": true,                    // model-server / 雲端模型可用
    "weather": { "temp_c": 26, "condition": "晴時多雲", "icon": "partly_cloudy" }  // 待機畫面用，可為 null
  }
}
```

| phase | 對應 UI | card |
|---|---|---|
| `idle` | 無對話層（顯示 base） | null |
| `listening` | UI-03 我在聽… | null（字幕用 transcript） |
| `thinking` | UI-04 思考中… | null |
| `responding` | UI-05 沉浸式 / UI-06 資訊式 / UI-07 / UI-08 | `speech` / `weather` / `info` / `quick_done` / `device` |
| `confirming` | UI-09 等待確認（麥克風保持開啟：說「確定／好／對」或「不要／先不要」等同按鈕，問句與其他話忽略；打字同理） | `confirm` |
| `working` | UI-12A 簡易執行 / UI-12B 長時間執行 | `working` |
| `error` | UI-10 任務失敗 | `error` |
| `follow_up` | UI-11 我在這裡 | null；剛回答完進來時沿用上一張回覆卡（`keep_card_in_follow_up`，預設開；麥克風已開，可直接追問） |

`presentation`：base 為 `standby` 時用 `expanded`；base 為 `home`／`app` 時用 `compact`（UI-13 浮動式對話，主畫面的方塊才不會被蓋住），但 `confirming` 與 `info` 卡改用 `expanded`。

### Card（以 `kind` 區分）

| kind | 欄位 | UI |
|---|---|---|
| `speech` | `text` | UI-05 |
| `weather` | `location`, `day_label`（如「明日天氣」）, `temp_c`, `condition`, `icon`, `rain_pct?`, `wind_kmh?`, `humidity_pct?`, `summary` | UI-06 |
| `info` | `title`, `body`, `items?: [{label, value}]`, `summary?` | UI-06 泛用版 |
| `quick_done` | `title`（鬧鐘已設定）, `value`（07:00）, `caption?`（明天早上）, `icon`（`alarm` \| `check` \| `timer` \| `reminder`） | UI-07 |
| `device` | `room`, `device`, `device_icon`（`ac` \| `light` \| `fan` \| `tv` \| `generic`）, `value`, `unit?`, `attrs?: [{icon, label}]`, `confirmed: bool`, `summary` | UI-08 / UI-13；`confirmed=false` 顯示「指令已送出」，**不得**顯示「設定完成」 |
| `confirm` | `request_id`, `question`, `detail?`, `icon?`, `confirm_label`, `cancel_label`, `timeout_s` | UI-09；逾時／斷線＝取消 |
| `working` | `request_id`, `title`, `step`, `progress: f32 \| null`（0–1）, `cancellable: bool` | `progress=null` → UI-12A；有值 → UI-12B。不得假造百分比 |
| `error` | `request_id?`, `title`, `reason`, `actions: ("retry" \| "cancel")[]` | UI-10；至少一個動作 |

`icon` 欄位一律為語意名稱（例如 `sunny`、`partly_cloudy`、`rain`、`alarm`、`ac`），由 web-ui 對應到圖示。
天氣圖示名稱：`sunny`、`partly_cloudy`、`cloudy`、`fog`、`drizzle`、`rain`、`heavy_rain`、`thunderstorm`、`snow`；web-ui 不認得的名稱顯示為 `partly_cloudy`。

## 5. HTTP API（agent，前綴 `/api`）

| 方法 路徑 | 說明 |
|---|---|
| `POST /api/auth` | 註冊、登入、重設密碼（見 §5.1） |
| `GET /api/auth/session` | 目前登入帳號（`session`、`username`） |
| `POST /api/auth/logout` | 撤銷本次登入並斷開連線（`signed_out`） |
| `GET /api/settings` | 目前會員的 `MemberSettings`（見 §5.2） |
| `PUT /api/settings` | 傳入一項 `SettingsChange`，回傳更新後的 `MemberSettings` |
| `GET /api/wake` | 目前會員的喚醒詞和聲紋欄位（§5.3） |
| `POST /api/wake` | 修改喚醒設定或核對本次喚醒（§5.3） |
| `GET /api/health` | `{ ok, agent_version, protocol, model_online }` |
| `GET /api/ui?device_id=` | 目前 UiSnapshot（除錯用） |
| `POST /api/frames?device_id=` | body 為 `image/jpeg`；鏡頭影格上傳 |
| `GET /api/tts/{utterance_id}` | TTS 音檔（`audio/wav` 或 `audio/mpeg`） |
| `GET /api/skills` | 已載入技能與工具清單 |
| `GET /api/processes` | 受管進程（model-server、kiosk 瀏覽器…）狀態 |
| `POST /api/processes/{name}/restart` | 重啟受管進程 |
| `GET /` | 托管 web-ui 靜態檔（`web-ui/dist`） |

### 5.1 會員與登入

v2 的線上客戶端先登入，取得工作階段憑證，再開啟 WebSocket。前端使用同源路徑，遠端部署需提供 HTTPS。開發站的首頁和註冊入口不要求 HTTP Basic 驗證。受保護 API 在未登入時回 401 和 JSON 錯誤，不發送 `WWW-Authenticate`。勿在網址、紀錄或模型訊息寫入帳密與憑證。

- `POST /api/auth` 接受 JSON 型別 `AuthRequest`。回覆為 `AuthReply`。各操作以 `type` 欄位區分。
- `register` 必填 `username`、`email`、`phone`、`gender`、`age`、`password`、`confirm_password`。帳號以文字開頭，共 2 至 32 字。帳號與信箱忽略大小寫，國際手機號碼使用 E.164，三欄分別唯一。性別可選 `female`、`male`、`other`、`undisclosed`，年齡是 1 至 120 的整數。兩者只供使用者分析。密碼 8 至 128 字，伺服器以 Argon2id 加隨機鹽雜湊。成功回 `registered`。
- `login` 傳入 `identifier`（帳號、信箱或含國碼的手機）及 `password`，成功回 `signed_in` 與 `username`、`token`。登入在目前分頁有效，最長 12 小時。伺服器重啟須重新登入。
- `reset_password` 比對 `username` 與 `email`，接受 `password` 和 `confirm_password` 作為新密碼。成功回 `password_reset` 並撤銷該會員所有登入與 WebSocket。不寄驗證信，不檢查信箱或手機所有權。**知道帳號與信箱的人都可以重設，開發站請用獨立測試資料。**
- 其他會員 HTTP 請求帶 `X-Jobs-Session`。WebSocket 握手提供 `jobs-v2` 與 `session.<token>` 兩個子協定，伺服器只選取 `jobs-v2`。服務端用會員 ID 區隔裝置對話與影格，音檔限收到該播放訊息的登入下載。會員共用這台機器的技能與家電設定。
- 回覆 `error` 包含 `message`。欄位錯誤為 400，未登入或登入資料錯誤為 401，註冊衝突為 409，超過嘗試上限為 429。已連線的客戶端收到 `session_expired` 時回到登入頁。

### 5.2 個人設定

兩個端點均依 `X-Jobs-Session` 辨識會員，拒絕指定他人 ID。回覆含 `username`、`email`、`phone`、`gender`、`age`、`system_prompt`、`services`、`agent_version` 和 `protocol`，不進入裝置快照或瀏覽器快取。更新以 `type` 區分，錯誤沿用 §5.1。

- `set_prompt` 接受 `system_prompt`（最多 1200 字）。儲存在該會員名下，從下一輪模型請求起補充預設提示詞，空字串恢復預設。同一會員的其他連線也會套用。
- `save_service` 接受 `provider`（`apple_music`、`google` 或 `netflix`）和 `note`（可留空，單行最多 80 字）。每項服務保留一筆，重複儲存會更新備註。
- `remove_service` 接受 `provider`，移除該服務的備註。此處只管理本人的清單，不處理外部平台授權或訂閱，也不把備註送給模型。

### 5.3 語音喚醒

`GET /api/wake` 和 `POST /api/wake` 使用 §5.1 的會員憑證，回覆 `WakeSettings` 包含 `keyword`（預設「賈維斯」）、`revision`（初始 0）和 `prints`（每筆只有 `slot`、`name`）。不回傳聲紋向量。POST 格式為 `WakeRequest`，包含 `revision` 與 `action`。成功修改後版本加一。舊版本回 409，客戶端需重新讀取，禁止用舊設定放行。

| action.type | 其他欄位 | 行為 |
|---|---|---|
| `set_keyword` | `keyword` | 2 至 10 個中文字，或 1 至 4 個詞典內的英文單字（2 至 32 字元） |
| `enroll` | `slot`、`name`、`embedding` | 儲存或取代第 1 至 3 格之一，名稱 1 至 20 字，特徵為 CAM++ 輸出的 192 維非零向量 |
| `rename` | `slot`、`name` | 只修改該筆名稱 |
| `remove` | `slot` | 刪除該筆聲紋。若全部刪除，只核對喚醒詞 |
| `verify` | `keyword`、有聲紋時附 `embedding` | 僅此操作回傳 `matched`。詞相同且沒有聲紋，或詞相同且任一筆餘弦相似度達 0.53 時通過 |

登入的主畫面瀏覽器依使用者選擇啟動前景偵測。Worker 在裝置內處理 16 kHz 單聲道音訊。待機與錄製期間不送 PCM。比對通過才送既有的 `ui_action: wake`，Agent 送 `capture` 後才傳對話語音。斷線、切到背景、播放回覆或對話進行中暫停偵測。觸控、打字和登入均不受聲紋限制。聲紋僅篩選免持觸發，不能阻擋錄音重播，亦非授權機制。

## 6. Agent → model-server（OpenAI 相容）

| 端點 | 用途 |
|---|---|
| `GET /v1/models` | 列出模型 |
| `POST /v1/chat/completions` | 對話，支援 `tools` / `tool_calls`、`stream: true`（SSE） |
| `POST /v1/audio/transcriptions` | 語音辨識（multipart：`file`, `model`, `language?`），回 `{ text }` |
| `POST /v1/audio/speech` | 語音合成（`{ model, input, voice, response_format }`），回音檔 |
| `GET /health` | `{ ok, llm, stt, tts }` 各後端狀態 |
| `GET /v1/system/hardware` | 偵測到的硬體與建議後端（非 OpenAI 標準，擴充） |

agent 只依賴上列 OpenAI 相容端點，因此可直接把 base_url 換成 DeepSeek、OpenAI、RunPod 上的 vLLM 等雲端服務。

## 7. 實作補充（以 jobs-protocol 與 agent 的行為為準）

- 匯出的 Schema 檔：`client_message`、`server_message`、`ui_snapshot`、`card`、`health_response`、`auth_request`、`auth_reply`、`member_settings`、`settings_change`、`wake_settings`、`wake_request`（`*.schema.json`）。
- 標 `?` 的欄位沒有值時省略；`transcript`、`card`、`status.weather`、`working.progress` 一律送出，沒有值時為 `null`。
- `quick_done.value`、`device.value`、`items[].value` 一律以**字串**輸出（例如 `"26"`）。
- `error` 訊息的 `code`：`protocol_mismatch`（送出後關閉連線）、`expected_hello`、`duplicate_hello`、`bad_message`、`unknown_stream`。
- Router 或觸控造成換頁時：phase 回到 `idle`，base 換成新頁面，不發語音。`go_home`／`open_app` 只換 base，不中斷進行中的對話；`go_standby` 會取消所有進行中的動作。
- `retry` 會重跑整個回合（文字或保存的語音），不只重跑失敗的工具。
- 非 `long_running` 的工具執行期間維持 `thinking`。
- 裝置斷線時：等待中的確認一律取消；`listening`／`follow_up` 回到 `idle`；`working` 中的工具會繼續執行。
- error 卡：可重試的錯誤顯示 `[retry, cancel]`，否則只有 `[cancel]`；`error_timeout_s` 後自動關閉。
- STT 結果為空時，靜默回到 `idle`。
- 客戶端一直沒送 `playback_done` 時，`follow_up_timeout_s` 後由安全計時器切到 `follow_up`。
- 語音播完就進入 `follow_up`（開麥克風），回覆卡片留在 `follow_up` 快照裡直到追問結束（`keep_card_in_follow_up`，預設 true），使用者回來仍看得到結果。
- web-ui：phase 與 card 不一致時以 card 為準；斷線時只顯示快取的 base 並加上離線標示，不顯示快取的對話層。

## 8. 典型流程

```
web-ui ──hello──────────────▶ agent ──welcome(ui: standby)──▶
使用者點球 ──ui_action wake──▶ agent ──ui(listening)、capture(mic:true)──▶
web-ui ──audio_start、PCM…、audio_end──▶ agent ──ui(thinking, transcript)──▶
agent ──STT/LLM/工具──▶ ──ui(responding, card)、play_audio──▶
web-ui ──playback_done──▶ agent ──ui(follow_up)──▶（逾時）──ui(idle)──▶
```
