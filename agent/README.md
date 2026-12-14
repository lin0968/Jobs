# agent — Ssun JOBS 本機程式（Rust）

agent 跑在使用者的電腦上（Windows / Linux / macOS，含 Raspberry Pi 等 ARM），是整台機器人的「指揮中心」：

- **控制畫面**：替每個裝置維護 `UiSnapshot`，透過 WebSocket 整份推送給 web-ui（畫面完全由 agent 決定）。
- **收集感測**：指揮 web-ui 開關麥克風／鏡頭，接收 PCM 語音與 JPEG 影格。
- **呼叫模型**：以 OpenAI 相容 API 呼叫 LLM / STT / TTS（本機 model-server，或 DeepSeek 等雲端服務）。**agent 本身不跑模型。**
- **管理技能**：掃描 `skills/`，把工具註冊給模型，以子程序執行工具（JSONL 協定）。
- **監督進程**：啟動並看管 model-server、kiosk 瀏覽器等，異常時以指數退避重啟。

通訊協定見 `docs/protocol.md`，技能格式見 `skills/SPEC.md`。

## 架構：外掛式執行環境

設計參考 **DeepSeek Harness（dsh）**：agent loop 本身也是外掛，路由器、工具註冊表、對話紀錄都可替換。

```
                         ┌──────────────────── jobs-agent（bin，axum + tokio）─────────────────────┐
 web-ui ──/ws, /api/*──▶ │  ws.rs / server.rs ── AppState ── Supervisor（model-server、kiosk…）      │
                         └──────────────┬───────────────────────────────────────────────────────────┘
                                        │ 每個 device_id 一個
                         ┌──────────────▼──────────── jobs-core（lib，平台無關）─────────────────────┐
                         │ Conversation（狀態機：idle→listening→thinking→responding→follow_up…）     │
                         │     │                                                                    │
                         │     ▼  Runtime（由 RuntimeBuilder + Plugin 組裝）                         │
                         │  ┌───────────┬─────────────┬──────────────┬─────────────┬─────────────┐  │
                         │  │ Router[]  │ AgentLoop   │ ToolRegistry │ LlmProvider │ SessionLog  │  │
                         │  │ RuleRouter│ ToolCalling │ ui_navigate  │ SpeechProv. │ JsonlSession│  │
                         │  │ (規則換頁) │ Loop        │ skill_read   │ OpenAiCompat│ Log         │  │
                         │  │           │             │ Subprocess-  │ / Mock      │             │  │
                         │  │           │             │ Tool（技能） │             │             │  │
                         │  └───────────┴─────────────┴──────────────┴─────────────┴─────────────┘  │
                         └──────────────────────────────────────────────────────────────────────────┘
                         jobs-protocol（lib）：所有訊息型別（serde + schemars）→ protocol/schema/*.json
```

一輪對話的流程：

1. 文字（或語音經 `SpeechProvider::transcribe`）→ `thinking`。
2. 依序詢問 `Router`；第一個回 `Handled` 的直接處理（例如「打開雲監視器」→ 換頁，不呼叫模型）。
3. 否則交給 `AgentLoop`：呼叫 LLM → 執行 tool_calls（`ToolExecutor` 由 Conversation 提供，負責確認卡／working 卡）→ 回饋結果 → 直到模型只回文字。
4. 工具回傳的卡片**原樣顯示**；只有文字時用 `speech` 卡；工具失敗時顯示 `error` 卡（retry 會重跑整輪）。
5. TTS 合成後送 `play_audio`，收到 `playback_done`（或沒有喇叭時延遲一下）→ `follow_up` → 逾時 → `idle`。

### Crate

| crate | 類型 | 內容 |
|-------|------|------|
| `crates/jobs-protocol` | lib + bin `export-schema` | 協定型別唯一來源；匯出 JSON Schema 到 `<repo>/protocol/schema/` |
| `crates/jobs-core` | lib | 外掛 trait、內建外掛、技能載入、子程序工具、Conversation 狀態機。**不含 axum、不用 OpenSSL** |
| `crates/jobs-agent` | lib + bin `jobs-agent` | axum 伺服器、設定檔、進程監督、指令列 |

## 建置、執行、測試

需要 Rust stable（`rustup default stable`）。Windows 需要 MSVC Build Tools。

```powershell
# PowerShell（在 agent\ 底下）
cargo build --release
Copy-Item jobs.example.toml jobs.toml      # 依需要修改
cargo run -p jobs-agent -- run --config jobs.toml
cargo run -p jobs-agent -- check-skills    # 檢查技能資料夾
cargo run -p jobs-agent -- print-config    # 印出實際生效的設定（金鑰遮蔽）

cargo test
cargo clippy --all-targets -- -D warnings
cargo fmt --check

# 協定有變更時重新產生 JSON Schema
cargo run -p jobs-protocol --bin export-schema
```

```bash
# bash（Linux / macOS / Git Bash）
cargo build --release
cp jobs.example.toml jobs.toml
JOBS_LLM_API_KEY=sk-xxx ./target/release/jobs-agent run --config jobs.toml
RUST_LOG=debug,tower_http=info cargo run -p jobs-agent -- run    # 詳細日誌
```

整合測試會以 `python`（Windows）／`python3`（其他）執行暫存的 Python 工具。

## 設定

完整說明見 [`jobs.example.toml`](jobs.example.toml)。重點：

| 鍵 | 預設 | 說明 |
|----|------|------|
| `bind` | `0.0.0.0:8000` | HTTP / WebSocket |
| `web_root` | `../web-ui/dist` | 靜態檔（SPA，找不到檔案時回 `index.html`；資料夾不存在時顯示說明頁） |
| `skills_dir` | `../skills` | 技能倉庫 |
| `data_dir` | `data` | 對話紀錄 `sessions/*.jsonl`、技能資料 `skills/<name>/` |
| `locale` | `zh-TW` | 傳給工具的 `JOBS_LOCALE` |
| `[llm]` | `base_url=http://127.0.0.1:8001/v1` | `api_key`、`model`、`system_prompt`、`temperature`、`timeout_s`、`health_interval_s` |
| `[speech]` | `enabled=true` | `base_url`／`api_key`（空＝沿用 llm）、`stt_model`、`tts_model`、`voice`、`language`、`response_format` |
| `[conversation]` | | `follow_up_timeout_s=60`、`listen_timeout_s=30`、`confirm_timeout_s=30`、`error_timeout_s=60`、`no_speaker_delay_ms=3000`、`max_steps=8`、`history_messages=20` |
| `[interpreters]` | `python`（Windows）/`python3`、`node` | 工具 runtime → 直譯器 |
| `[[processes]]` | | `name`、`command[]`、`cwd`、`env`、`autostart=true`、`restart="always"\|"on-failure"\|"never"` |

環境變數覆寫：`JOBS_CONFIG`、`JOBS_BIND`、`JOBS_WEB_ROOT`、`JOBS_SKILLS_DIR`、`JOBS_DATA_DIR`、`JOBS_LOCALE`、
`JOBS_LLM_BASE_URL`、`JOBS_LLM_API_KEY`、`JOBS_LLM_MODEL`、`JOBS_SPEECH_BASE_URL`、`JOBS_SPEECH_API_KEY`、`JOBS_SPEECH_ENABLED`。
日誌等級用 `RUST_LOG`。

換成雲端模型（例如 DeepSeek）：

```powershell
$env:JOBS_LLM_BASE_URL = "https://api.deepseek.com/v1"
$env:JOBS_LLM_API_KEY  = "sk-..."
$env:JOBS_LLM_MODEL    = "deepseek-chat"
$env:JOBS_SPEECH_ENABLED = "false"   # DeepSeek 沒有語音端點；或把 speech.base_url 指向 model-server
```

## HTTP / WebSocket

v2 客戶端先依 [會員流程](../docs/protocol.md#51-會員與登入) 登入。帳號保存在 `data_dir/accounts.sqlite3`，備份須保護個資。重設只比對帳號和信箱，無法驗證信箱所有權，請保留外層存取管制，勿直接對外開放。

| 路徑 | 說明 |
|------|------|
| `POST /api/auth` | 註冊、登入、重設密碼 |
| `GET /api/auth/session`、`POST /api/auth/logout` | 取得登入帳號、登出 |
| `GET /ws` | WebSocket（hello → welcome；ping/pong；user_text；ui_action；audio_start/PCM/audio_end；playback_done） |
| `GET /api/health` | `{ ok, agent_version, protocol, model_online }` |
| `GET /api/ui?device_id=` | 目前 UiSnapshot（除錯用） |
| `POST /api/frames?device_id=` | JPEG 影格（每裝置只保留最新一張，`Runtime::frames`，供日後視覺工具使用） |
| `GET /api/tts/{id}` | TTS 音檔（記憶體快取最近 64 筆） |
| `GET /api/skills` | 技能與工具清單 |
| `GET /api/processes`、`POST /api/processes/{name}/restart` | 受管進程狀態／重啟（`autostart=false` 的進程也用它啟動） |
| `GET /*` | web-ui 靜態檔 |

CORS 全開（開發用）。

## 跨平台與行動裝置移植

- `jobs-core` 只依賴 tokio、reqwest（**rustls**，不用 OpenSSL）、serde 等純 Rust 套件，沒有 axum，也沒有 `cfg` 以外的平台專屬程式碼，可直接交叉編譯到 `aarch64-unknown-linux-gnu`（Raspberry Pi）、Android、iOS。
- 行動裝置嵌入方式（規劃）：以 Tauri 2 mobile 或 uniffi 包裝 `Runtime` + `Conversation`。`Conversation` 的輸入是一般方法呼叫（`wake`、`user_text`、`audio`、`ui_action`…），輸出是 `broadcast::Receiver<ServerMessage>`，不綁定 WebSocket，可直接接到原生 UI。
- iOS 不允許啟動子程序：在 iOS 上不要註冊 `SkillsPlugin`（或改寫成內嵌工具）；Android 可執行有限的子程序。
- 進程監督（`jobs-agent::supervisor`）只在桌面版使用：Unix 以 process group 結束整個進程樹；Windows 用 `taskkill /T` 並把子進程放進 Job Object（agent 被強制結束也不留孤兒進程）。
- Windows 上 `command[0]` 必須是 `.exe`；`.cmd`/`.bat` 請用 `["cmd", "/c", "xxx.cmd"]`。
- LAN 上的手機／平板使用麥克風需要 HTTPS（`getUserMedia` 安全環境），目前 agent 只提供 HTTP，見 CLAUDE.md 待辦。

## 擴充

### 新增外掛

```rust
use std::sync::Arc;
use jobs_core::{Plugin, RuntimeBuilder};

struct MyPlugin;
impl Plugin for MyPlugin {
    fn name(&self) -> &str { "my_plugin" }
    fn register(&self, b: &mut RuntimeBuilder) -> anyhow::Result<()> {
        b.add_tool(Arc::new(MyTool::new()));          // 工具
        b.add_router(Arc::new(MyRouter));             // 路由器（依加入順序執行）
        // b.set_agent_loop(Arc::new(MyLoop));        // 替換整個推理迴圈
        // b.set_session_log(Arc::new(MyLog));        // 替換對話紀錄
        // b.set_llm(...) / b.set_speech(...)         // 替換模型供應者
        Ok(())
    }
}
// jobs-agent/src/server.rs 的 build_runtime_with()：b.plugin(&MyPlugin)?;
```

### 新增規則路由

`RuleRouter`（`crates/jobs-core/src/router.rs`）：

- 換頁：`router.add_nav_rule(&["關鍵字", ...], Base::App { app_id: "xxx".into() })`，或直接修改 `RuleRouter::zh_tw()`。
  規則：清理後的句子 ≤ 12 字，且「整句就是關鍵字」或「關鍵字以外只剩換頁動詞（打開、切到…）」才會觸發。
- 取消用語：`cancel_words`；「返回」類：`back_words`。
- 更複雜的規則請實作 `Router` trait，回傳 `RouteOutcome::Handled(RouteAction::…)` 或 `PassThrough`。

### 新增內建工具

實作 `Tool`（`spec()`、選擇性的 `meta()`、`call()`），在 `BuiltinsPlugin` 或自訂外掛中 `add_tool`。
工具不直接碰畫面：要換頁回傳 `ToolOutput::success(..).with_effect(ToolEffect::Navigate(base))`；要顯示卡片用 `.with_card(card)`；
`meta().confirm = true` 會先顯示確認卡，`long_running = true` 會顯示 working 卡並接受 `ctx.report(ToolProgress{..})`。

一般功能請優先寫成**技能**（`skills/<name>/`，任何語言，見 `skills/SPEC.md`），不需要重新編譯 agent。
