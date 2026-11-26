# protocol — 共用通訊協定

core 與前端之間所有訊息格式的**唯一來源**是 `src/jarvis_protocol/models.py`（Pydantic）。

```
src/jarvis_protocol/models.py   ← 只改這裡
        │ python -m jarvis_protocol.export_schema
        ▼
schema/*.json                   ← JSON Schema（自動產生，要提交）
        │ npm run gen:ts
        ▼
ts/*.d.ts                       ← 前端用的 TypeScript 型別（自動產生，要提交）
```

## 修改協定的步驟

1. 修改 `models.py`；若是不相容的變更，把 `PROTOCOL_VERSION` 加 1
2. 在 `protocol/` 下執行（使用 core 的 venv）：
   ```powershell
   ..\core\.venv\Scripts\python -m jarvis_protocol.export_schema
   npm run gen:ts
   npm run check
   ```
3. 同步修改 core 與前端，跑 core 測試

## 訊息一覽（WebSocket `/ws`，JSON 文字訊息）

| 方向 | type | 說明 |
|------|------|------|
| 客戶端 → core | `hello` | 連線後第一個訊息，宣告 `role`（face / body / debug） |
| 客戶端 → core | `touch` | 觸控事件（手勢 + 0~1 相對座標） |
| 客戶端 → core | `text_input` | 文字輸入 |
| 客戶端 → core | `ping` | 心跳 |
| core → 客戶端 | `welcome` | 回應 hello，附上 `client_id` 與目前快照 |
| core → 客戶端 | `state` | 狀態變更廣播（完整 `RobotSnapshot`） |
| core → 客戶端 | `pong` | 心跳回應 |
| core → 客戶端 | `error` | 錯誤（`code` + `message`） |

`RobotSnapshot` 每次變更 `revision` +1，前端只要保留最新快照即可渲染（也可存進快取供離線顯示）。

音訊/影像串流尚未定義（WebSocket 二進位 或 WebRTC 待決定）。

## 前端使用方式

```ts
import type { ServerMessage, ClientMessage, RobotSnapshot } from "../protocol/ts";
```
