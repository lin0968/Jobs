# Ssun JOBS

Jarvis 風格的 AI 機器人電腦：用瀏覽器當作臉和身體的螢幕，本機的 Rust 程式當大腦的指揮中心，模型可以在本機推論，也可以放在雲端。

| 部分 | 說明 | 文件 |
|---|---|---|
| [`web-ui/`](web-ui/) | 網頁 UI（PWA）：腹部螢幕（照 UI/UX V2 選稿實作）與頭部螢幕 | [README](web-ui/README.md) |
| [`agent/`](agent/) | 本機程式（Rust）：控制畫面、對話協調、呼叫模型、管理工具與進程 | [README](agent/README.md) |
| [`model-server/`](model-server/) | 模型服務（Python）：OpenAI 相容的 LLM／語音辨識／語音合成閘道 | [README](model-server/README.md) |
| [`skills/`](skills/) | 技能倉庫：`SKILL.md` + JSON Schema 工具 | [README](skills/README.md)、[SPEC](skills/SPEC.md) |

設計文件：[架構](docs/architecture.md)・[通訊協定](docs/protocol.md)・[決策紀錄](docs/decisions.md)・[UI 規格](docs/ui/body-ui-spec.md)・[UI/UX V2 PDF](docs/ui/Ssun_JOBS_Global_AI_UIUX_V2.pdf)

## 快速開始（開發環境）

需要：Rust（stable）、Node.js 20 以上、Python 3.11 以上。

```powershell
# 1. 模型服務（先用假資料模式，不需要 GPU）
cd model-server
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m jobs_model_server serve --config profiles/dev-mock.yaml

# 2. 建置網頁 UI
cd web-ui
npm install
npm run build

# 3. 啟動本機程式（會托管 web-ui，並載入 skills/）
cd agent
cargo run -p jobs-agent -- run --config jobs.example.toml
# 開啟 http://localhost:8000/?role=body
```

只想看 UI 的話：`cd web-ui; npm install; npm run dev`，然後開啟 http://localhost:5173/?demo=1 。

macOS／Linux 把 `.venv\Scripts\python` 換成 `.venv/bin/python`。

> Windows 注意：專案路徑若含中文（例如 `假維斯`），Python 3.11 在 `pip install -e` 後可能因為以 cp950 讀取 `.pth` 而無法啟動 venv。可以先設定 `$env:PYTHONUTF8 = "1"`，或依 [model-server/README.md](model-server/README.md) 的說明把 `.pth` 改成相對路徑。

## 多人協作

請看 [CONTRIBUTING.md](CONTRIBUTING.md)。各部分的負責人定義在 [.github/CODEOWNERS](.github/CODEOWNERS)。
