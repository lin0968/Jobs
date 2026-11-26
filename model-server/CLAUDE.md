# model-server — 模型服務

先讀根目錄 `CLAUDE.md`。

## 範圍

- 以統一 API 提供 LLM、語音辨識（STT）、語音合成（TTS），之後加視覺
- 後端可切換：本地模型（引擎待定）或雲端 API；**模型來源尚未決定，新增後端前先問使用者**
- 只給 core 呼叫，預設綁 `127.0.0.1:8001`

## API（OpenAI 風格子集，見 `src/jarvis_models/schemas.py`）

| 方法 | 路徑 | 說明 |
|------|------|------|
| GET | `/health` | 目前各能力使用的後端 |
| POST | `/v1/chat/completions` | `{messages:[{role,content}]}` → `choices[0].message.content` |
| POST | `/v1/audio/transcriptions` | multipart `file`（+ `language`）→ `{text}` |
| POST | `/v1/audio/speech` | `{input, voice?, response_format}` → 音訊 bytes |

此 API 是 core 與 model-server 之間的契約；變更時要同步更新 core 的 `ModelClient`。

## 結構

- `backends/base.py`：`LLMBackend` / `STTBackend` / `TTSBackend` 介面
- `backends/echo.py`：佔位實作（不需模型）
- `backends/registry.py`：設定名稱 → 後端類別；新增後端在此註冊
- `config.py`：`JARVIS_MODEL_*` 環境變數或 `.env`（見 `.env.example`）

## 指令（在 model-server/ 下）

```powershell
python -m venv .venv; .venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\uvicorn jarvis_models.main:app --reload --port 8001
.venv\Scripts\python -m pytest
```

## 待辦

- [ ] 選定 LLM 後端（Ollama / llama.cpp / 雲端 API）並實作；支援串流回應
- [ ] STT 後端（例如 faster-whisper），中文辨識
- [ ] TTS 後端（中文語音），選擇音色
- [ ] VisionBackend：人臉偵測/辨識
- [ ] 依小電腦硬體評估模型大小與量化；本地失敗時改用雲端的備援策略
- [ ] 模型檔下載/管理說明（模型檔不進版本控制）
