# model-server（子專案）

## 範圍

Python FastAPI 模型閘道，對 agent 提供 **OpenAI 相容 API**（LLM / STT / TTS），
後端可切換本地引擎（vLLM、llama.cpp、Ollama、faster-whisper、piper）或雲端（DeepSeek、OpenAI、RunPod），
並可以子程序啟動/關閉本地引擎、偵測硬體給出建議。

只改 `model-server/` 內的檔案。需要改到 agent 依賴的介面（`docs/protocol.md` §6）時先告知使用者。

## 介面（agent 依賴，不可破壞）

依 `docs/protocol.md` §6：

| 端點 | 契約 |
|---|---|
| `GET /v1/models` | OpenAI 格式 `{object: "list", data: [{id, object: "model", ...}]}`（可加擴充欄位） |
| `POST /v1/chat/completions` | OpenAI Chat Completions；`stream: true` 回 SSE（`data: ...` / `data: [DONE]`）；`tools`、`tool_choice` 原樣轉發、`tool_calls` 原樣回傳 |
| `POST /v1/audio/transcriptions` | multipart `file`, `model`, `language?` → `{ "text": "..." }` |
| `POST /v1/audio/speech` | JSON `{model, input, voice, response_format}` → 音檔位元組（本地後端產生 `audio/wav`） |
| `GET /health` | `{ ok, llm, stt, tts }`，各為 `{ok, default, backend, routes}`；不需驗證 |
| `GET /v1/system/hardware` | 硬體偵測 + `recommendation`（擴充端點） |

- 預設綁定 `127.0.0.1:8001`；設定 `auth.api_keys` 後需 `Authorization: Bearer <key>`（/health 除外）。
- 錯誤一律 OpenAI 格式 `{"error": {"message", "type", "code"}}`；上游錯誤主體原樣透傳。
- echo 後端的 `/tool <name> <json>` 規則是 agent 整合測試在用的，修改前先確認。

## 結構

- `src/jobs_model_server/config.py`：設定模型、YAML 載入、`${ENV}` 內插、`JOBS_MS_*` 覆寫（env > YAML）
- `router.py`：model 名稱 → 路由 → 後端；/v1/models 與 /health 彙整
- `backends/`：`base.py`（介面與註冊表）、`http.py`（OpenAI 相容上游用戶端）、`llm.py`、`stt.py`、`tts.py`
- `launcher.py`：`launch` 子程序（Windows `CREATE_NEW_PROCESS_GROUP` + `taskkill /T`；POSIX 新 session + killpg）
- `hardware.py`：OS/CPU/RAM/NVIDIA/Apple Silicon 偵測與 `recommend()`
- `profiles/`：現成設定；`dev-mock.yaml` 必須與 `config.DEV_MOCK` 一致（有測試）

## 指令

```powershell
cd model-server
python -m venv .venv; .venv\Scripts\python -m pip install -e ".[dev]"
# 專案路徑含中文時（Python 3.11 以 cp950 讀 .pth），安裝後必須執行：
Set-Content -Encoding ascii .venv\Lib\site-packages\_editable_impl_jobs_model_server.pth "../../../src"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m jobs_model_server serve                       # dev-mock
.venv\Scripts\python -m jobs_model_server serve --config profiles/ollama.yaml
.venv\Scripts\python -m jobs_model_server detect
.venv\Scripts\python -m jobs_model_server check-config --config profiles/runpod.yaml
```

## 慣例

- 核心只能依賴純 Python 套件；重型引擎（faster-whisper、sherpa-onnx、MeloTTS…）一律延遲匯入並放 optional extras。
- 跨平台：子程序用 `subprocess`（在執行緒中），不要用 `asyncio.create_subprocess_*`（Windows 事件迴圈限制）。
- 秘密只透過 `${ENV}` 或環境變數提供，`config.yaml` 已 gitignore。
- 新後端要補測試；外部 HTTP 以 respx 模擬，不打真實網路。

## 待辦

- [ ] 喚醒詞引擎（sherpa-onnx keyword spotter；前身專案實測可用）→ 新增端點或由 agent 端處理，需與 agent 協調介面
- [ ] 聲紋辨識 / 說話者 ID（sherpa-onnx speaker embedding）
- [ ] sherpa-onnx STT/TTS 後端（離線、輕量，適合弱裝置）
- [ ] MeloTTS 後端（前身專案中文朗讀品質佳）
- [ ] 串流 STT（WebSocket 或 OpenAI Realtime 風格），降低語音延遲
- [ ] whisper.cpp `whisper-server` 的 launch 範例 profile（前身專案使用）
- [ ] TTS 格式轉換（wav → mp3/opus，需 ffmpeg 或 pyav）
- [ ] 路由失敗時自動備援（例：本地 LLM 掛掉改走雲端）
- [ ] 視覺模型（mmproj / VLM）與 `/v1/chat/completions` 的 image_url 支援驗證
- [ ] 下載模型的輔助指令（參考前身專案 `cloud/fetch_models.py`）
- [ ] RunPod 一鍵部署腳本與 CUDA 版 Dockerfile 實測
