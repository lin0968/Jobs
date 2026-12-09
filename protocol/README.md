# protocol/ — 自動產生的協定 JSON Schema

> ⚠️ **本資料夾的 `schema/*.json` 是自動產生的檔案，請勿手動修改。** 但要提交到版本控制。

協定的**唯一來源**是 Rust crate `agent/crates/jobs-protocol`（serde + schemars）；
人讀版說明在 `docs/protocol.md`。

## 檔案

| 檔案 | 內容 |
|------|------|
| `schema/client_message.schema.json` | web-ui → agent 的 WebSocket 訊息（`ClientMessage`，以 `type` 區分） |
| `schema/server_message.schema.json` | agent → web-ui 的 WebSocket 訊息（`ServerMessage`，以 `type` 區分） |
| `schema/ui_snapshot.schema.json` | 畫面狀態 `UiSnapshot`（base / conversation / status） |
| `schema/card.schema.json` | 對話卡片 `Card`（以 `kind` 區分；技能工具回傳的 `card` 也用這個格式） |
| `schema/health_response.schema.json` | `GET /api/health` 回應 |

格式為 JSON Schema draft-07（`definitions`），方便 `json-schema-to-typescript` 等工具使用。

## 重新產生

修改 `agent/crates/jobs-protocol/src/lib.rs` 之後：

```powershell
cd agent
cargo run -p jobs-protocol --bin export-schema            # 預設輸出到 <repo>/protocol/schema/
cargo run -p jobs-protocol --bin export-schema -- <資料夾>  # 或指定輸出資料夾
```

接著通知 web-ui 執行 `npm run gen:protocol` 重新產生 TypeScript 型別，並同步更新 `docs/protocol.md`。
不相容的變更要把 `PROTOCOL_VERSION` 加 1（agent 會拒絕版本不符的客戶端）。
