# web-shared — 前端共用套件

face-app 與 body-app 共用的程式碼，以 TS 原始碼直接提供（不需打包）。

| 檔案 | 內容 |
|------|------|
| `src/useJarvis.ts` | 與 core 的 WebSocket：hello 握手、接收狀態、15 秒心跳、指數退避重連、快照快取 |
| `src/cache.ts` | 裝置端快取（目前 localStorage 存最新快照；之後可換 IndexedDB） |
| `src/useWakeLock.ts` | 螢幕常亮 |
| `src/index.ts` | 匯出全部，並轉出 `@jarvis/protocol` 的型別 |

## 規則

- 修改後要確認兩個 App 都能通過：`npm run typecheck`（根目錄）
- `PROTOCOL_VERSION` 必須與 `protocol/src/jarvis_protocol/models.py` 一致
- 只放兩個 App 都需要的東西；單一 App 專用的邏輯留在該 App
