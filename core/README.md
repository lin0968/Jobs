# core — 假維斯 AI 主服務（大腦）

FastAPI 服務：維護機器人狀態、協調對話、透過 WebSocket 推送狀態給手機（臉）與平板（身體），並托管兩者的前端靜態檔。

## 安裝

```powershell
cd core
python -m venv .venv
.venv\Scripts\python -m pip install -e ..\protocol -e ".[dev]"
```

## 啟動

```powershell
.venv\Scripts\uvicorn jarvis_core.main:app --reload --host 0.0.0.0 --port 8000
```

或 `.venv\Scripts\jarvis-core`（讀取 `.env` 設定，可啟用 HTTPS）。設定請參考 `.env.example`。

- API 文件：http://localhost:8000/docs
- WebSocket：`ws://<host>:8000/ws`

## 測試

```powershell
.venv\Scripts\python -m pytest
```

## 程式結構

| 檔案 | 職責 |
|------|------|
| `main.py` | `create_app()` 組裝各元件、掛載前端靜態檔 |
| `config.py` | 設定（環境變數 `JARVIS_*` / `.env`） |
| `state.py` | `StateManager`：持有 `RobotSnapshot`，變更時通知監聽者 |
| `hub.py` | `ConnectionHub`：管理 WebSocket 連線、廣播狀態 |
| `ws.py` | `/ws` 端點：hello 握手 → 事件迴圈 |
| `api.py` | REST：`GET /api/health`、`GET/PATCH /api/state`、`GET /api/clients` |
| `brain.py` | `Brain`：把文字/觸控事件轉為狀態流程（thinking → speaking → idle） |
| `model_client.py` | `ModelClient` 介面；目前為 `EchoModelClient` 佔位，之後改接 model-server |

## 快速手動測試

```powershell
# 改變表情，所有已連線的前端會收到 state 廣播
curl -X PATCH http://localhost:8000/api/state -H "Content-Type: application/json" -d '{\"emotion\":\"happy\",\"caption\":\"哈囉\"}'
```
