# web-ui — Ssun JOBS 瀏覽器介面

機器人電腦的螢幕介面（React 18 + TypeScript + Vite + PWA）。在任何現代瀏覽器執行：
腹部平板（橫向 4:3，主要目標）、頭部螢幕、Windows／Linux／macOS 桌機、Android Chrome、iPhone Safari。

- **畫面完全由 agent 決定**：agent 透過 WebSocket 推送整份 `UiSnapshot`，web-ui 只負責呈現、動畫與收集輸入；
  畫面是快照的純函式（`src/view/model.ts`），不自行推論狀態（例如不會自己顯示「設定完成」）。
- **感測器由 agent 指揮**：收到 `capture` 才開麥克風／鏡頭；收到 `play_audio` 才播放語音。
- 協定：[`../docs/protocol.md`](../docs/protocol.md)（唯一介面）。畫面規格：[`../docs/ui/body-ui-spec.md`](../docs/ui/body-ui-spec.md)。

## 快速開始

```powershell
cd web-ui
npm install
npm run dev          # http://localhost:5173 ，/ws 與 /api 代理到 http://localhost:8000（agent）
```

| 指令 | 說明 |
|---|---|
| `npm run dev` | 開發伺服器（port 5173，`host: true` 可從區網連入）。agent 位址可用環境變數 `SSUN_AGENT=http://192.168.1.10:8000` 覆寫 |
| `npm run build` | 型別檢查＋打包到 `dist/`（base `/`，由 agent 托管於 `GET /`） |
| `npm run preview` | 預覽打包結果（port 4173，同樣代理 /ws、/api） |
| `npm run typecheck` | TypeScript strict 檢查 |
| `npm test` | vitest 單元測試（快照→畫面對應、VAD、降頻、重連退避） |
| `npm run gen:protocol` | 由 `../protocol/schema/*.json`（agent 匯出）產生 `src/protocol/generated.ts`；資料夾不存在時印出說明並正常結束 |

## 執行模式（網址參數）

| 參數 | 說明 |
|---|---|
| （無） | 正式模式：連 agent（同源 `/ws`），角色 `body`（腹部螢幕） |
| `?role=face` | 頭部螢幕：全螢幕眼睛表情（佔位），依 `conversation.phase` 變化；點畫面＝喚醒 |
| `?demo=1` | **demo 模式**：不需要 agent，左下角浮動面板可切換 14 張選稿畫面、播放情境 A–D（PDF p.18–21）、查看 UI 送出的動作。按鈕會有模擬的 agent 反應 |
| `?demo=ui-09` | demo 並直接開啟某畫面（id 見 `src/demo/fixtures.ts`，如 `ui-12b`、`x-08-sent`） |
| `?clock=live` | demo 模式下使用真實時間（預設固定 11/26 星期四 09:41，方便與選稿對照） |
| `?debug=1` | 顯示文字輸入框、鍵盤按鈕、右下角除錯標籤（畫面編號、連線、session、RTT） |
| `#register`、`#forgot` | 尚未登入時可直達註冊、重設密碼頁面 |

實際連線前先登入，註冊後以帳號、信箱或手機搭配密碼登入。手機可選國碼再輸入當地號碼，或直接使用完整國際號碼。登出位於右上齒輪的「個人資訊」。開發站直接顯示會員頁。重設密碼僅比對帳號和註冊信箱，無寄信驗證，請用獨立測試資料。

會員連線只送往同源，已停用 `?agent=` 覆寫。開發時可用 `SSUN_AGENT` 設定 Vite 代理。

左下角「打字」可展開輸入列（送 `user_text`），「縮小」與 Esc 都會保留草稿。點時鐘進入應用程式清單，點 Ssun 回時鐘。清單連線中且無對話或播放時，閒置 60 秒也會回到時鐘。

右上齒輪開啟獨立的設定頁。五個分頁提供個人資訊與登出、語音喚醒、系統提示詞、關聯帳號管理、程式資訊與免責聲明。提示詞按會員儲存，下一次提問生效。服務清單可記錄 Apple Music、Google、Netflix 帳號備註，官方登入另開分頁，尚未串接播放器或第三方授權。

## 畫面對照（選稿 ↔ 快照）

| 選稿 | 截圖 | 快照條件 | 元件 |
|---|---|---|---|
| UI-01 主畫面 | `docs/ui/mockups/ui-01-home.png` | `base.kind = home`、`phase = idle` | `BaseLayer` → 四宮格 |
| UI-02 待機 | `ui-02-standby.png` | `base.kind = standby`、`phase = idle` | `BaseLayer` → 大時鐘＋天氣膠囊（`status.weather`） |
| UI-03 聆聽中 | `ui-03-listening.png` | `phase = listening`（字幕 `transcript`） | `ConversationLayer` |
| UI-04 思考中 | `ui-04-thinking.png` | `phase = thinking` | 〃 |
| UI-05 沉浸式回答 | `ui-05-immersive.png` | `card.kind = speech` | 〃 |
| UI-06 資訊式回答 | `ui-06-info.png` | `card.kind = weather`／`info` | `WeatherCardView`／`InfoCardView` |
| UI-07 簡短任務完成 | `ui-07-quick-done.png` | `card.kind = quick_done` | `QuickDoneCardView` |
| UI-08 功能式任務完成 | `ui-08-device-done.png` | `card.kind = device`；`confirmed=false` 顯示「指令已送出」 | `DeviceCardView`＋`DeviceResultPill` |
| UI-09 等待確認 | `ui-09-confirm.png` | `card.kind = confirm`（倒數 `timeout_s`） | `ConfirmCardView`＋`ConfirmActions` |
| UI-10 任務失敗 | `ui-10-error.png` | `card.kind = error`（`actions` 重試／取消） | `ErrorCardView`＋`ErrorActions` |
| UI-11 等待繼續對話 | `ui-11-follow-up.png` | `phase = follow_up` | 〃 |
| UI-12A 簡易任務執行 | `ui-12a-working.png` | `card.kind = working`、`progress = null`（只有轉圈，無百分比） | 〃 |
| UI-12B 長時間任務執行 | `ui-12b-progress.png` | `card.kind = working`、`progress` 0–1 | `ProgressCardView` |
| UI-13 浮動式對話 | `ui-13-overlay.png` | `presentation = compact`（任何 phase／卡片皆可） | `ConversationLayer` → `Compact` |

`presentation` 由 agent 決定：`hidden` 不顯示對話層、`expanded` 全螢幕、`compact` 底部浮動條。

**觸控 → `ui_action`**（只送語意動作，不送座標）：

| 觸控 | 送出 |
|---|---|
| 待機時鐘或空白處 | `go_home` |
| 清單點 Ssun 或閒置 60 秒 | `go_standby` |
| 右上齒輪 | `open_app` ＋ `settings` |
| 跟我說話、說話中／等待中的光球、浮動條的光球 | `wake` |
| 主畫面四宮格 | `open_app` ＋ `app_id`（`camera`／`drive`／`docs`／`home_butler`） |
| 功能頁左上返回 | `go_home` |
| 確認卡「確認」／「取消」 | `confirm`／`reject` ＋ `request_id` |
| 失敗卡「重新嘗試」／「取消」 | `retry`／`cancel` ＋ `request_id`（若卡片有） |
| 執行中卡片「取消」（`cancellable=true`） | `cancel` ＋ `request_id` |
| 浮動條右上 × | `dismiss` |

## 語音喚醒

在設定的「個人資訊」下方開啟「語音喚醒」。預設關閉。按裝置和會員記住開關，透過 HTTPS 或 localhost 取得麥克風權限。前景待機時說「賈維斯」，等紅色麥克風亮起再提問。可改成其他中文詞或英文詞典內的短語。切到背景、登出或斷線時停止偵測。短暫切換分頁或斷線會清空音訊並保留模型 90 秒，關閉功能或登出則直接釋放模型。比對超過 5 秒時取消本次喚醒，避免延遲開啟對話。

每個帳號有三格聲紋。請先取得錄音者同意，按「開始錄製」，等到畫面提示再用平常音量說三次喚醒詞。五秒後自動儲存，可重新命名、重錄或刪除。已錄製時符合任一格才喚醒，無聲紋時任何人說出喚醒詞都能觸發。語音喚醒可能誤判，也無法排除錄音重播。觸控入口與登入不依賴聲紋。

兩個模型及英文詞典都在 [public/wake/v1](public/wake/v1/NOTICE.txt)，由本站按需載入，無需在 model-server 設定。瀏覽器需支援 WebAssembly SIMD、Worker 和麥克風。僅使用關鍵詞約需載入 26 MB，使用聲紋時多約 41 MB（壓縮前）。原音不會作為聲紋上傳，只有 192 維特徵送交會員 API。更新聲紋模型需同時更新模型版號與既有向量的遷移策略。

## 連線

- 連線後送 `hello`（`protocol: 2`、`role`、`device_id`（首次產生後存在 localStorage）、`capabilities`、`screen`）。
- 每 15 秒 `ping`；35 秒沒收到任何訊息就斷線重連。
- 斷線後以指數退避重連（0.5 s 起、×2、上限 15 s、±20% 抖動）；頁面回到前景或網路恢復時立即重試。
- 最後一份快照存在 sessionStorage，登出時清除；斷線超過 3 秒顯示離線標示，底層顯示快取（時鐘、天氣），**對話層不顯示**（舊的「等待確認」會誤導，且斷線＝取消）。
- Screen Wake Lock 保持螢幕常亮（不支援的瀏覽器略過）。

## 擷取（agent 指揮）

**麥克風**（`capture{mic:true}`）：

1. `getUserMedia` 取得音訊（開啟回音消除、降噪、自動增益）。
2. AudioWorklet（不支援時退回 ScriptProcessor）取出 Float32 → 降頻到 16 kHz 單聲道 → 每 40 ms 一框 → s16le。
3. 立即送 `audio_start {sample_rate:16000, channels:1, encoding:"pcm_s16le"}`，接著每框一個二進位訊息。
4. 客戶端能量式 VAD：開口後靜音 800 ms → `audio_end{reason:"vad"}`；單段超過 15 s → `audio_end{reason:"timeout"}`。
5. 一段結束後若 agent 仍未關麥克風，進入等待：偵測到開口才開新的一段，並補上約 320 ms 前導音。
6. `capture{mic:false}` 或斷線 → 進行中的串流送 `audio_end{reason:"manual"}` 並關閉麥克風。

**鏡頭**（`capture{camera:true, camera_interval_ms}`）：依間隔（預設 1000 ms）把影格畫到 canvas（最寬 640 px）→ JPEG（品質 0.7）→ `POST /api/frames?device_id=`；上一張還在上傳就跳過。雲監視器頁會顯示這個鏡頭預覽。

**語音播放**：`play_audio` 依序排隊播放 `url`，每段播完送 `playback_done`；`stop_audio` 立即停止並清空佇列。瀏覽器擋下自動播放時會提示「點一下螢幕以啟用聲音」，並仍送出 `playback_done` 避免 agent 卡住。

### HTTPS 注意

`getUserMedia` 只能在**安全環境**使用：`https://` 或 `http://localhost`。用區網 IP（`http://192.168.x.x:8000`）開啟時麥克風／鏡頭無法使用，畫面會顯示「需要 HTTPS 安全連線」。
解法：agent 以 HTTPS 提供服務（例如 mkcert 產生本地 CA 憑證，並在平板／手機上信任該 CA），或在 Chrome 以 `chrome://flags/#unsafely-treat-insecure-origin-as-secure` 暫時放行（僅限開發）。
`hello.capabilities.mic/camera` 會如實回報目前是否可用。

## 版面與縮放

- 以選稿 1150×800（約 10:7）為基準，所有尺寸以 `--u`（＝選稿高度的 1/100）表示，用 `#root` 的 container query 單位計算，畫面等比縮放。
- 橫向（平板 4:3／16:10、桌機 16:9）完整呈現選稿版面；直向（手機）改以寬度為準，並把左右排列的卡片改成上下排列。
- 字型只用系統中文字型（Noto Sans TC → PingFang TC → Microsoft JhengHei），不下載網路字型。
- 支援 `prefers-reduced-motion`、`backdrop-filter` 不支援時退回半透明實色。

## 資料夾結構

```
web-ui/
├─ index.html、vite.config.ts、tsconfig.json、package.json
├─ public/icon.svg                 PWA 圖示
├─ scripts/gen-protocol.mjs        JSON Schema → src/protocol/generated.ts
└─ src/
   ├─ main.tsx、App.tsx            進入點；依 ?role / ?demo 選擇
   ├─ BodyApp.tsx                  腹部螢幕外殼（狀態列＋底層＋對話層）
   ├─ config.ts                    網址參數、時間參數、URL 組合
   ├─ protocol/                    協定型別（types.ts 手寫；index.ts 為唯一匯入點）
   ├─ connection/                  AgentConnection（WebSocket）、useAgent、退避、device_id、快照快取
   ├─ capture/                     麥克風（MicCapture）、鏡頭、TTS 播放、MediaController、pcm/vad 純函式
   ├─ view/model.ts                UiSnapshot → 畫面模型（純函式，有測試）
   ├─ ui/                          StatusBar、BaseLayer、ConversationLayer、cards、Orb、icons
   ├─ face/FaceApp.tsx             頭部螢幕表情（佔位）
   ├─ demo/                        假快照（14 張選稿＋情境 A–D）、假 agent、demo 面板
   ├─ hooks/                       時鐘、電量、螢幕常亮
   └─ styles/                      tokens、base、orb、screens、face、demo
```
