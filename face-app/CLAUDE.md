# face-app — 手機（臉）

先讀根目錄 `CLAUDE.md`。

## 範圍

- 全螢幕顯示機器人臉，依 core 廣播的 `RobotSnapshot.state` / `emotion` 切換表情與動畫
- 與 core 斷線時顯示「離線」臉（前端自行判斷）
- 之後：用手機前鏡頭與麥克風擷取影音串流給 core、播放 TTS 語音

## 技術與結構

- React 19 + TypeScript + Vite + vite-plugin-pwa；屬於根目錄的 npm workspace
- 連線、快取、螢幕常亮來自 `@jarvis/web-shared`（`useJarvis("face")`、`useWakeLock`）——**跨 App 共用的邏輯放 web-shared，不要寫在這裡**
- 型別來自 `@jarvis/protocol`（自動產生，不要手動定義訊息型別）
- `src/App.tsx`：目前是 CSS 佔位表情（`LOOKS` 對照表）
- 打包後由 core 托管於 `/face/`（vite `base: "/face/"`）

## 指令（在根目錄執行）

```powershell
npm run dev:face          # http://localhost:5173/face/ ，/ws 與 /api 代理到 core:8000
npm run build -w face-app # 輸出 face-app/dist，core 會自動托管
npm run typecheck -w face-app
```

開發時先啟動 core。手機測試需同一區網，並使用 HTTPS 才能開鏡頭/麥克風。

## 待辦

- [ ] 正式表情設計與動畫（考慮 SVG / Canvas / Lottie / Rive），表情切換過場
- [ ] 各狀態動畫：listening（聆聽波形）、thinking、speaking（嘴型與音量同步）
- [ ] 待機時的眨眼、視線隨機移動等「活著」的細節
- [ ] 鏡頭/麥克風擷取並串流到 core（協定待定，先在 protocol 定義）
- [ ] 播放 core 下發的 TTS 音訊
- [ ] PWA 正式圖示、kiosk 全螢幕、防止誤觸/縮放
