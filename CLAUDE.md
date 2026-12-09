# Ssun JOBS（假維斯）— 多人開發 monorepo

一台 Jarvis 風格的 AI 機器人電腦。由四個部分組成，各自有負責人、自己的 `README.md` 與 `CLAUDE.md`：

| 資料夾 | 內容 | 技術 |
|--------|------|------|
| `web-ui/` | 網頁 UI（PWA）。腹部螢幕照 `docs/ui/Ssun_JOBS_Global_AI_UIUX_V2.pdf` 實作，頭部螢幕先做表情佔位；畫面由 agent 控制，負責收音、擷取鏡頭與播放語音 | React + TypeScript + Vite |
| `agent/` | 本機程式。不跑模型；負責控制 UI、呼叫大模型、管理工具與技能、管理進程（model-server、kiosk 瀏覽器） | Rust（tokio、axum） |
| `model-server/` | 模型服務。提供 OpenAI 相容 API（LLM／STT／TTS），依硬體選用 vLLM、llama.cpp、Ollama，或轉送到雲端（DeepSeek、RunPod…） | Python（FastAPI） |
| `skills/` | 技能倉庫。`SKILL.md` + JSON Schema 工具，以子程序 + JSONL 執行 | 規格與語言無關，範例用 Python |
| `protocol/` | agent 匯出的 JSON Schema（自動產生，**不要手動修改**） | — |
| `docs/` | 架構、協定、決策、UI 規格與選稿 | Markdown |

必讀：[docs/architecture.md](docs/architecture.md)、[docs/protocol.md](docs/protocol.md)、[skills/SPEC.md](skills/SPEC.md)、[docs/decisions.md](docs/decisions.md)。

## 跨部分的規則

- **web-ui 只和 agent 溝通**（`/ws`、`/api`），不直接呼叫 model-server 或技能。
- **協定的唯一來源是 `agent/crates/jobs-protocol`**。要修改協定時：先改 Rust 型別 → `cargo run -p jobs-protocol --bin export-schema` → web-ui 執行 `npm run gen:protocol` → 同步更新 `docs/protocol.md`。有不相容的變更時，把 `PROTOCOL_VERSION` 加 1。
- **技能規格的唯一來源是 `skills/SPEC.md`**，修改時要同時更新 agent 的 SkillLoader。
- agent 只依賴 OpenAI 相容端點，model-server 不可以破壞這些端點。
- 在某個部分工作時，先讀該資料夾的 `CLAUDE.md`；只修改自己負責的資料夾。需要改到別人的介面時（特別是協定），先告知使用者。
- 全部程式都要能在 Windows/Linux/macOS 執行；web-ui 還要能在 Android/iPhone 的瀏覽器執行。只能在特定系統執行的技能，必須標註 `platforms`。

## 常用指令

```powershell
# agent（Rust）
cd agent; cargo run -p jobs-agent -- run --config jobs.example.toml
cargo test; cargo clippy --all-targets -- -D warnings; cargo fmt --check
cargo run -p jobs-protocol --bin export-schema      # 協定變更後執行

# web-ui
cd web-ui; npm install; npm run dev                 # http://localhost:5173 （?demo=1 不需要 agent）
npm run typecheck; npm test; npm run build          # build 產生 dist/，由 agent 托管
npm run gen:protocol                                # 由 protocol/schema 產生 TS 型別

# model-server
cd model-server; python -m venv .venv; .venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m jobs_model_server serve --config profiles/dev-mock.yaml
.venv\Scripts\python -m pytest

# skills
cd skills; python -m venv .venv; .venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python scripts/validate.py; .venv\Scripts\python -m pytest
```

## 慣例

- 文件與註解使用**繁體中文**；程式碼的識別字使用英文。
- Commit 訊息用繁體中文，開頭標註範圍，例如 `agent: 新增 SkillLoader`、`web-ui: UI-09 倒數`。
- 一個 PR 只改一個部分；協定變更另外開 PR，並請相關的負責人審查（見 `.github/CODEOWNERS`）。
- 遇到 `docs/decisions.md`「待決定」中列出的事項時，先詢問使用者，不要自行假設。
