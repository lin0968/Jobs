# model-server（Ssun JOBS 模型閘道）

提供 **OpenAI 相容 API** 的 Python FastAPI 服務，統一封裝 LLM、語音辨識（STT）、語音合成（TTS）。
agent（Rust 本機程式）只認 OpenAI 相容端點，因此：

- 硬體夠強時，model-server 轉發到本機引擎（vLLM / llama.cpp `llama-server` / Ollama / faster-whisper / piper），
  必要時還能替你啟動、監看、關閉引擎子程序；
- 硬體太弱時，轉發到雲端（DeepSeek、OpenAI、RunPod 上的 vLLM…）；
- 開發與測試時，全部使用模擬後端（echo / mock），不需要任何模型。

核心只依賴純 Python 套件，可在 Windows / Linux / macOS 執行；重型引擎皆為可選。

## 快速開始

PowerShell（Windows）：

```powershell
cd model-server
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m jobs_model_server detect          # 看硬體與建議 profile
.venv\Scripts\python -m jobs_model_server serve           # 無設定檔 → 內建 dev-mock，127.0.0.1:8001
curl.exe http://127.0.0.1:8001/health
.venv\Scripts\python -m pytest
```

bash（Linux / macOS）：

```bash
cd model-server
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m jobs_model_server detect
.venv/bin/python -m jobs_model_server serve --config profiles/ollama.yaml
curl http://127.0.0.1:8001/health
.venv/bin/python -m pytest
```

本機語音辨識需要另外安裝：`pip install -e ".[stt-local]"`（faster-whisper）。

> **Windows + 中文路徑注意**：Python 3.11/3.12 以系統編碼（cp950）讀取 `.pth`，而 `pip install -e` 寫入的
> `.pth` 是 UTF-8 絕對路徑，專案放在含中文的資料夾（例如 `假維斯`）時，venv 會出現
> `UnicodeDecodeError: 'cp950' codec can't decode ...` 而無法啟動 Python。安裝後執行下列指令，
> 把 `.pth` 改成相對路徑即可（Python 3.13 起已改用 UTF-8，不需要）：
>
> ```powershell
> Set-Content -Encoding ascii .venv\Lib\site-packages\_editable_impl_jobs_model_server.pth "../../../src"
> ```

其他指令：

```bash
python -m jobs_model_server serve --config profiles/local-llamacpp.yaml --host 127.0.0.1 --port 8001
python -m jobs_model_server check-config --config profiles/cloud-deepseek.yaml   # 印出合併後設定（秘密已遮蔽）
```

## Profiles：依硬體選擇

`python -m jobs_model_server detect` 的 `recommendation.profile` 會依下表給建議：

| profile | 適用硬體 | LLM | STT | TTS |
|---|---|---|---|---|
| `dev-mock.yaml` | 任何（開發/測試；**無設定檔時的預設**） | echo | mock | mock |
| `local-vllm-cuda.yaml` | NVIDIA VRAM ≥ 16GB（Linux / WSL2） | vLLM（自動啟動） | faster-whisper CUDA | piper |
| `local-llamacpp.yaml` | NVIDIA 6～16GB、Apple Silicon、RAM ≥ 16GB 的 CPU 主機 | llama-server（自動啟動，Qwen3.5-4B Q4_K_M） | faster-whisper | piper |
| `ollama.yaml` | 同上，想要最簡單安裝 | Ollama `/v1` | faster-whisper | piper |
| `cloud-deepseek.yaml` | 弱裝置（小電腦、RAM < 16GB） | DeepSeek 雲端 | faster-whisper base（CPU int8），可切 OpenAI | piper，可切 OpenAI |
| `runpod.yaml` | 本機弱、租 RunPod GPU | 轉發到 RunPod | 轉發到 RunPod | 轉發到 RunPod |

> 前身專案實測表現良好的組合：llama.cpp + Qwen3.5 GGUF（4B Q4_K_M；弱機 2B / 0.8B）、whisper（small，
> 給繁體中文提示句可避免簡體字輸出，本服務的 faster_whisper 後端預設即會帶）、MeloTTS、sherpa-onnx（喚醒詞/聲紋），
> 部署在 RunPod RTX 4090。MeloTTS 與 sherpa-onnx 後端尚未移植（見 CLAUDE.md 待辦）。

使用方式：`serve --config profiles/<name>.yaml`，或複製成 `config.yaml`（已 gitignore）再改。

## 設定

完整說明見 [`config.example.yaml`](config.example.yaml)。重點：

```yaml
server: {host: 127.0.0.1, port: 8001}
auth: {api_keys: []}            # 非空時需 Authorization: Bearer <key>（/health 除外）
llm:                            # stt / tts 格式相同
  default: local                # 未知 model → 這條路由
  routes:
    local:
      backend: openai_compat    # 後端種類
      models: [qwen3.5-4b]      # 請求的 model 命中即走這條
      options: {base_url: http://127.0.0.1:8080/v1, model: qwen3.5-4b}
      launch:                   # 可選：由 model-server 啟動引擎，關閉時結束
        command: [llama-server, -m, models/x.gguf, --port, "8080", --jinja]
        ready_url: http://127.0.0.1:8080/health
```

- **設定檔來源**：`--config` → 環境變數 `JOBS_MS_CONFIG` → `./config.yaml` → 內建 dev-mock。
- **`${ENV}` 內插**：`api_key: ${DEEPSEEK_API_KEY}`、`${VAR:-預設}`，金鑰不進檔案。
- **環境變數覆寫**：`JOBS_MS_SERVER__PORT=9001`、`JOBS_MS_LLM__DEFAULT=cloud`、
  `JOBS_MS_AUTH__API_KEYS='["k"]'`（巢狀用 `__`，清單用 JSON；路由名稱請用小寫）。
- **路由**：請求的 `model` 符合某路由的 `models`（或路由名稱）就用該路由；否則用 `default`。
  `openai_compat` 會把 `model` 換成 `options.model`（若有設定），其餘欄位原樣轉發。

### 接 DeepSeek

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
.venv\Scripts\python -m jobs_model_server serve --config profiles/cloud-deepseek.yaml
```

也可以讓 agent 直接把 base_url 指向 `https://api.deepseek.com/v1`（agent 只依賴 OpenAI 相容端點），
但經過 model-server 可以同時保有本機 STT/TTS 與 `/health`。

### 接 RunPod

1. **Pod（推薦）**：在 RunPod GPU Pod 上執行本專案映像（見下方 Docker），設定 `JOBS_MS_AUTH__API_KEYS`，
   並在 RunPod 開放 HTTP 埠 8001。本機以 `runpod.yaml` 轉發：

   ```bash
   export RUNPOD_BASE_URL=https://<pod-id>-8001.proxy.runpod.net/v1
   export RUNPOD_API_KEY=<遠端 model-server 的 api key>
   python -m jobs_model_server serve --config profiles/runpod.yaml
   ```

2. **Serverless vLLM**：`RUNPOD_BASE_URL=https://api.runpod.ai/v2/<endpoint-id>/openai/v1`、
   `RUNPOD_API_KEY=<RunPod API key>`，並把 `runpod.yaml` 的 stt/tts `default` 改成本機路由（serverless vLLM 只有 LLM）。

### Docker（RunPod / 雲端 GPU）

```bash
docker build -t jobs-model-server model-server
docker run --gpus all -p 8001:8001 -e JOBS_MS_AUTH__API_KEYS='["change-me"]' \
  -e JOBS_MS_CONFIG=/app/profiles/dev-mock.yaml jobs-model-server
```

`Dockerfile` 使用 CPU 基底映像（python:3.11-slim），檔內註解說明 CUDA 版本作法
（例如以 `vllm/vllm-openai` 為基底並使用 `local-vllm-cuda.yaml`）。對外開放時**務必設定 api_keys**。
RunPod 會依小時計費，不用時請 Stop / Terminate pod。

## API

預設綁定 `127.0.0.1:8001`。設定 `auth.api_keys` 後，除 `/health` 外都需要 `Authorization: Bearer <key>`。
錯誤回應為 OpenAI 格式 `{"error": {"message", "type", "code"}}`；上游的錯誤主體原樣透傳。

| 端點 | 說明 |
|---|---|
| `GET /v1/models` | 所有路由的模型名稱（含擴充欄位 `kind`、`route`、`backend`、`default`） |
| `POST /v1/chat/completions` | OpenAI Chat Completions。非串流與 `stream: true`（SSE 原樣透傳）；`tools`、`tool_choice` 原樣轉發，`tool_calls` 原樣回傳 |
| `POST /v1/audio/transcriptions` | multipart：`file`、`model`、`language?`、`prompt?`、`response_format?`（json/text）、`temperature?` → `{"text": "..."}` |
| `POST /v1/audio/speech` | JSON：`model`、`input`、`voice`、`response_format`（預設 wav）、`speed?` → 音檔位元組 |
| `GET /health` | `{ok, llm, stt, tts, version}`；每個能力含 `ok`、`default`、`backend`、`routes`（各路由狀態與 launch 子程序狀態） |
| `GET /v1/system/hardware` | 偵測到的硬體（OS、CPU、RAM、NVIDIA GPU、Apple Silicon、PATH 中的引擎）與 `recommendation` |

回應標頭 `X-Jobs-Route` 標示實際使用的路由。

### echo 模擬 LLM（整合測試用）

- 回覆最後一則 user 訊息。
- user 訊息為 `/tool <name> <json>` 且請求 `tools` 中有 `<name>` → 回傳 `tool_calls`（`finish_reason: tool_calls`），串流也支援。
- 最後一則是 `tool` 訊息 → 回覆 `工具結果：<content>`（讓 agent 工具迴圈能結束）。

## 新增後端

1. 在 `src/jobs_model_server/backends/` 的 `llm.py` / `stt.py` / `tts.py`（或新模組）中繼承
   `LLMBackend` / `STTBackend` / `TTSBackend`，設定類別屬性 `name`，並加上 `@register`。
2. 實作必要方法：
   - LLM：`chat(body) -> dict`、`chat_stream(body) -> AsyncIterator[bytes]`（連線與狀態檢查要在回傳迭代器之前完成）
   - STT：`transcribe(TranscriptionRequest) -> str`
   - TTS：`synthesize(SpeechRequest) -> SpeechResult`
   - 可選：`health()`、`aclose()`
3. 重型相依套件請**延遲匯入**（在第一次使用時 import），並加到 `pyproject.toml` 的 optional extras。
4. 新模組要在 `backends/__init__.py` 匯入以完成註冊；在設定檔中以 `backend: <name>` 使用；補上測試。

## 專案結構

```
model-server/
├─ pyproject.toml / Dockerfile / config.example.yaml
├─ profiles/                    # 現成設定
├─ src/jobs_model_server/
│  ├─ __main__.py               # CLI：detect / serve / check-config
│  ├─ app.py                    # FastAPI 端點、驗證、錯誤格式
│  ├─ config.py                 # YAML + ${ENV} + JOBS_MS_* 覆寫
│  ├─ router.py                 # model → 路由 → 後端、/health 彙整
│  ├─ launcher.py               # 引擎子程序啟動 / 就緒等待 / 關閉
│  ├─ hardware.py               # 硬體偵測與建議
│  ├─ audio.py                  # WAV 工具
│  └─ backends/                 # base / http（共用上游用戶端）/ llm / stt / tts
└─ tests/
```
