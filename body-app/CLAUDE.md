# body-app — 平板（身體）

先讀根目錄 `CLAUDE.md`。

## 範圍

- 資訊面板：狀態、時間、字幕/對話紀錄，之後擴充天氣、行事曆、通知等
- 觸控操作：手勢事件送回 core（`touch` 訊息）、文字輸入（`text_input`）
- 常用面板資料快取在裝置內，離線時顯示快取內容
- 可選：使用平板鏡頭/麥克風

## 技術與結構

- React 19 + TypeScript + Vite + vite-plugin-pwa；屬於根目錄的 npm workspace
- 連線、快取、螢幕常亮來自 `@jarvis/web-shared`（`useJarvis("body")`、`useWakeLock`）——**跨 App 共用的邏輯放 web-shared，不要寫在這裡**
- 型別來自 `@jarvis/protocol`（自動產生，不要手動定義訊息型別）
- **UI 規格：`docs/ui/body-ui-spec.md`**（硬性規則 R1~R7、狀態機、卡片結構、Token）；選稿截圖在 `docs/ui/mockups/`
- 結構：
  - `src/App.tsx`：組裝「底層＋對話層」，處理導覽、浮動條自動收起、demo/live 切換
  - `src/view/types.ts`：對話層畫面模型（phase、card、task）。**協定 v2 擴充前的暫時本地型別**，落地後改用 `@jarvis/protocol`
  - `src/view/fromSnapshot.ts`：目前協定 v1 快照 → 畫面模型（只能對應少數狀態）
  - `src/ui/`：`StatusBar`、`BaseLayer`（待機／主畫面／功能頁）、`ConversationLayer`（expanded / compact）、`cards`、`Orb`、`Icon`
  - `src/styles/`：`tokens.css`（設計 Token）、`orb.css`、`app.css`
  - `src/demo/`：假資料情境與切換面板
  - `src/config.ts`：前端計時參數
- 打包後由 core 托管於 `/body/`（vite `base: "/body/"`）

## 指令（在根目錄執行）

```powershell
npm run dev:body          # http://localhost:5174/body/ ，/ws 與 /api 代理到 core:8000
# 假資料展示（不需 core）：http://localhost:5174/body/?demo=ui-03
#   ←/→ 切換情境、D 顯示／隱藏面板；情境定義在 src/demo/fixtures.ts
# 若 5174 被 Windows 保留，可改用：npm run dev -w body-app -- --port 6143
npm run build -w body-app
npm run typecheck -w body-app
```

## 待辦

- [x] 全域 AI 互動層假資料版（14 張選稿＋補充狀態，見 `?demo`）
- [ ] protocol v2（spec §7）落地後：刪除 `view/types.ts` 重複型別、`fromSnapshot` 改讀 card/task/transcript、按鈕改送 `ui_action`（目前暫送 `text_input`）
- [ ] 光球依實際麥克風／TTS 音量律動（目前為固定動畫）
- [ ] 待機畫面天氣資料（需面板資料協定；live 模式目前不顯示）
- [ ] 功能頁內容（雲監視器、雲端硬碟、文書處理、智慧管家）
- [ ] 手勢辨識：double_tap、long_press、swipe（可抽到 web-shared 供 face-app 共用）
- [ ] 對話紀錄（需 core / protocol 支援歷史訊息）
- [ ] 面板資料的協定與快取（IndexedDB）
- [ ] 設定頁（core 位址、音量、亮度…）
- [ ] PWA 正式圖示、kiosk 全螢幕
