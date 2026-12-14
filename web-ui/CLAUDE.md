# web-ui（Ssun JOBS 瀏覽器介面）

## 範圍

- 只負責「呈現、動畫、收集輸入」：腹部螢幕（`role=body`，主要）、頭部螢幕（`role=face`，佔位表情）。
- 畫面是 agent 推送的 `UiSnapshot` 的**純函式**（`src/view/model.ts`）。不得在前端推論 AI 狀態
  （例如自行顯示「設定完成」、自行假造進度百分比、自行收起對話層）。
- 只改 `web-ui/` 內的檔案。需要改協定時先告知使用者，並以 Rust crate `agent/crates/jobs-protocol` 為準。

## 介面

- **唯一介面是 [`docs/protocol.md`](../docs/protocol.md)**：WebSocket `/ws`（hello/ping/user_text/ui_action/audio_*/playback_done ⇄ welcome/ui/pong/capture/play_audio/stop_audio/error）與 HTTP `/api/frames`、`/api/tts/*`。
- 不直接呼叫 model-server、skills 或任何其他服務。
- 協定型別一律從 `src/protocol`（`index.ts`）匯入。`types.ts` 是手寫鏡像；agent 匯出 JSON Schema 後執行
  `npm run gen:protocol` 產生 `generated.ts`，比對無誤後把 `index.ts` 改為匯出 generated（保留 `PROTOCOL_VERSION`）。
- 畫面規格：[`docs/ui/body-ui-spec.md`](../docs/ui/body-ui-spec.md)；選稿：`docs/ui/mockups/*.png`。

## 指令

```powershell
cd web-ui
npm install
npm run dev          # 5173，代理 /ws、/api → http://localhost:8000（SSUN_AGENT 可覆寫）
npm run typecheck
npm test
npm run build        # → dist/，agent 托管於 /
npm run gen:protocol
```

開發不需要 agent：`http://localhost:5173/?demo=1`（demo 面板可跳 14 張選稿、播情境 A–D）。
其他參數：`?role=face`、`?debug=1`、`?agent=host:port`、`?clock=live`（見 README）。

## 慣例

- 文件與註解用繁體中文；識別字英文；協定欄位保持 snake_case。
- TypeScript strict；純邏輯（view model、VAD、降頻、退避）放獨立模組並寫 vitest 測試。
- 尺寸一律用 `calc(N * var(--u))`（N ＝ 選稿像素 ÷ 8），不要用 px／vh 寫死；直向調整寫在 `screens.css` 的 `@container root (orientation: portrait)`。
- 圖示以協定的語意名稱查表（`src/ui/icons.tsx`），新增名稱時同時補線條圖示；未知名稱顯示 `generic`。
- 新增卡片種類：先改協定 → `types.ts` → `view/model.ts` 的 `screenFor`（測試）→ `ConversationLayer` 的 Expanded 與 Compact → demo fixtures。

## 待辦

- [ ] agent 匯出 JSON Schema 後改用 `generated.ts`，並在 CI 比對手寫型別。
- [ ] 在真實裝置驗證麥克風／鏡頭（Android Chrome、iPad Safari）與 HTTPS 憑證流程。
- [ ] 擷取失敗（權限被拒、無 HTTPS）時通知 agent 的協定訊息（目前只在畫面提示；協定未定義）。
- [ ] 說話中光球隨 TTS 音量律動（目前為固定律動；可用 AnalyserNode）。
- [ ] 頭部螢幕表情等設計稿定案後取代佔位眼睛。
- [ ] 四大功能內頁（雲監視器串流來源、雲端硬碟、文書處理、智慧管家）。
- [x] 獨立設定頁與會員設定。關聯帳號僅提供備註與官方登入連結，播放器串接授權留待後續。
- [ ] 休眠（調暗）狀態：協定目前沒有 `sleeping`，待 agent 定義。
- [ ] 背景任務膠囊（spec §2.3）：需要協定提供底層為 home/app 時的背景任務資訊。
- [ ] 視覺 QA：在 1024×768、1280×800、2000×1200、手機直向逐張比對選稿；必要時以 Playwright 截圖做視覺回歸。
