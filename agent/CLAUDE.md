# agent/ — 本機程式（Rust）

## 範圍

使用者電腦上的常駐程式：控制 web-ui 畫面（推送 `UiSnapshot`）、接收語音／影格、呼叫 OpenAI 相容 LLM/STT/TTS、
管理技能與工具、監督受管進程（model-server、kiosk 瀏覽器）。**不跑模型。**
只改 `agent/` 與（由 export-schema 產生的）`protocol/schema/`；要動到其他子專案的介面時先告知使用者。

## 結構

| 路徑 | 內容 |
|------|------|
| `crates/jobs-protocol/` | 協定型別（serde + schemars），**唯一來源**；bin `export-schema` |
| `crates/jobs-core/` | 平台無關的核心 lib：`LlmProvider`、`SpeechProvider`、`Router`、`Tool`/`ToolRegistry`、`AgentLoop`/`ToolExecutor`、`SessionLog`、`Plugin`/`RuntimeBuilder`/`Runtime`、`Conversation` |
| `crates/jobs-core/src/providers/` | `OpenAiCompatProvider`（reqwest + rustls）、`MockProvider`（測試） |
| `crates/jobs-core/src/{skills,subprocess,builtin}.rs` | 技能載入（SKILL.md + tools/*.json）、子程序工具（SPEC §4 JSONL）、內建工具 `ui_navigate`、`skill_read` |
| `crates/jobs-agent/` | bin `jobs-agent`：axum 伺服器（`server.rs`、`ws.rs`）、設定（`config.rs`）、進程監督（`supervisor.rs`） |
| `jobs.example.toml` | 設定範例（`jobs.toml` 不進版本控制） |

## 對外介面（本子專案擁有）

- **協定**：`crates/jobs-protocol/src/lib.rs`。修改後必須：
  1. `cargo run -p jobs-protocol --bin export-schema`（更新 `<repo>/protocol/schema/*.json`，要提交）
  2. 同步更新 `docs/protocol.md`
  3. **通知 web-ui**（它用 `npm run gen:protocol` 由 schema 產生 TS 型別）
  4. 不相容變更：`PROTOCOL_VERSION` 加 1
- **HTTP / WebSocket**：見 `docs/protocol.md` §2–§5。
- **技能執行協定**：依 `skills/SPEC.md`（由 skills 子專案擁有；agent 只實作）。
- **對 model-server**：只用 OpenAI 相容端點 `/v1/chat/completions`、`/v1/audio/transcriptions`、`/v1/audio/speech`、`/v1/models`。

## 規則

- `jobs-core` 不得依賴 axum、OpenSSL 或平台專屬 crate（必要時放在 `cfg(...)` 後）；要能嵌入 Android/iOS。
- 畫面狀態只由 `Conversation` 產生；工具回傳的卡片原樣顯示，**不得假造成功**（`device` 卡 `confirmed` 由工具決定）。
- 文件與註解用繁體中文，識別字用英文。
- 提交前：`cargo test`、`cargo clippy --all-targets -- -D warnings`、`cargo fmt --check` 全過。

## 常用指令

```powershell
cd agent
cargo run -p jobs-agent -- run --config jobs.toml
cargo run -p jobs-agent -- check-skills
cargo run -p jobs-agent -- print-config
cargo test; cargo clippy --all-targets -- -D warnings; cargo fmt --check
cargo run -p jobs-protocol --bin export-schema
```

## 待辦

- [x] web-ui 內建關鍵詞與聲紋模型。Agent 核對會員聲紋，通過後由 web-ui 送 `ui_action: wake`。
- [ ] 人臉偵測喚醒
- [ ] LLM 串流（SSE `stream: true`）：邊生成邊顯示字幕／分句 TTS，縮短首句延遲
- [ ] STT 串流／伺服器端 VAD（目前依賴客戶端 `audio_end`）
- [ ] 視覺工具：讀取 `Runtime::frames` 最新影格送多模態模型；需要時由 Conversation 送 `capture{camera:true}`
- [ ] LAN 部署的 HTTPS（`getUserMedia` 需要安全環境）：內建 rustls TLS + mkcert／本地 CA 說明；裝置配對與存取權杖（auth）
- [ ] 行動裝置嵌入：Tauri 2 mobile 或 uniffi 包裝 `Runtime` + `Conversation`；iOS 停用子程序技能
- [ ] 待機畫面天氣（`status.weather`）：定期呼叫天氣技能更新
- [ ] 對話歷史持久化與摘要（目前只在記憶體保留最近 `history_messages` 則）
- [ ] 確認卡 `detail`／`icon` 由工具定義提供（SPEC 目前只有 `confirm_template`）
- [ ] 多裝置協同（face 與 body 共用對話 vs. 各自獨立；目前每個 `device_id` 一個 Conversation）
