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
- `src/App.tsx`：目前是佔位版面（狀態徽章、時鐘、字幕、輸入框；觸控只送 tap）
- 打包後由 core 托管於 `/body/`（vite `base: "/body/"`）

## 指令（在根目錄執行）

```powershell
npm run dev:body          # http://localhost:5174/body/ ，/ws 與 /api 代理到 core:8000
npm run build -w body-app
npm run typecheck -w body-app
```

## 待辦

- [ ] 版面設計（橫向平板），面板元件化（時鐘、天氣、行事曆、對話紀錄、通知）
- [ ] 手勢辨識：double_tap、long_press、swipe（可抽到 web-shared 供 face-app 共用）
- [ ] 對話紀錄（需 core / protocol 支援歷史訊息）
- [ ] 面板資料的協定與快取（IndexedDB）
- [ ] 設定頁（core 位址、音量、亮度…）
- [ ] PWA 正式圖示、kiosk 全螢幕
