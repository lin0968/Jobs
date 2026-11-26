# 假維斯（Jarvis-like AI 機器人電腦）

## 專案概述

一台外觀為機器人造型的 AI 電腦，由三個實體部件組成：

| 部件 | 硬體 | 角色 |
|------|------|------|
| **臉部** | 手機 | 以瀏覽器顯示表情動畫；用手機鏡頭/麥克風當「眼睛與耳朵」 |
| **身體** | 平板 | 以瀏覽器顯示資訊面板、觸控操作介面；也可提供鏡頭/麥克風 |
| **大腦** | 身體內的小電腦（硬體尚未決定） | 執行 AI 網頁服務、本地模型、硬體控制 |

核心理念：**所有 AI 邏輯集中在小電腦上的網頁服務**；手機與平板只是「瘦客戶端」，透過瀏覽器連線取得當前狀態並呈現，常用資料快取在裝置內（PWA），斷線時仍能顯示基本畫面。

## 系統架構

```
   ┌────────────── 手機（臉）──────────────┐   ┌────────────── 平板（身體）────────────┐
   │ face-app (PWA)                       │   │ body-app (PWA)                       │
   │ 表情動畫 / 鏡頭 / 麥克風 / 喇叭        │   │ 資訊面板 / 觸控 / 鏡頭 / 麥克風        │
   └──────────────┬───────────────────────┘   └──────────────┬───────────────────────┘
                  │  WebSocket（狀態推播、事件）+ HTTP（資料）+ 媒體串流（音訊/影像）
                  └──────────────────┬───────────────────────┘
                                     ▼
   ┌──────────────────────── 小電腦（區域網路內）────────────────────────┐
   │ core  (Python / FastAPI)                                         │
   │  ├ 狀態機：idle / listening / thinking / speaking / ...           │
   │  ├ 對話與任務協調、記憶、工具呼叫                                    │
   │  ├ 接收前端的音訊/影像/觸控事件，推播狀態給前端                       │
   │  └ 托管 face-app / body-app 的靜態檔                                │
   │        │ HTTP                          │ IPC / HTTP                │
   │        ▼                               ▼                           │
   │ model-server                       hardware                        │
   │  LLM / STT / TTS / 視覺推論          馬達、燈光等實體動作               │
   │  （本地模型或雲端 API 的統一介面）       （經 MCU 序列埠等）              │
   └─────────────────────────────────────────────────────────────────────┘
```

## 子專案

| 資料夾 | 內容 | 技術 |
|--------|------|------|
| `core/` | AI 主服務（大腦）。狀態機、對話協調、WebSocket 推播、REST API、托管前端靜態檔 | Python 3.11+、FastAPI、uvicorn、Pydantic |
| `model-server/` | 模型服務。統一封裝 LLM、語音辨識(STT)、語音合成(TTS)、視覺（人臉辨識等）；後端可切換本地模型或雲端 API | Python、FastAPI；推論引擎待定（Ollama / llama.cpp / faster-whisper 等） |
| `face-app/` | 手機臉部前端。全螢幕表情動畫、依狀態切換表情、擷取鏡頭與麥克風串流回 core、播放語音 | React + TypeScript + Vite + PWA |
| `body-app/` | 平板身體前端。資訊面板（時間、天氣、對話紀錄、通知…）、觸控操作、可選鏡頭/麥克風 | React + TypeScript + Vite + PWA |
| `hardware/` | 實體動作控制。馬達、燈光等驅動，對 core 提供簡單的指令介面 | Python；MCU 韌體（如 ESP32/Arduino）待定 |
| `protocol/` | 共用通訊協定。前端↔core 訊息、core→hardware 指令；以 Pydantic 為唯一來源，匯出 JSON Schema 再產生 TypeScript 型別 | Pydantic → JSON Schema → TS（json-schema-to-typescript） |
| `web-shared/` | face-app 與 body-app 共用的前端程式碼：core 連線 hook、裝置快取、螢幕常亮 | TypeScript + React（npm workspace 套件） |
| `docs/` | 設計文件、硬體接線、部署說明 | Markdown |

### 子專案之間的規則

- **前端不直接呼叫 model-server 或 hardware**，一律經過 `core`。
- **通訊格式以 `protocol/` 為唯一來源**；修改訊息格式時，先改 `protocol/`，再同步 core 與前端。
- `model-server` 對 core 提供穩定介面（建議相容 OpenAI 風格 API），讓模型可替換而不影響 core。
- 面板/表情所需的常用資料由前端快取（Service Worker + IndexedDB/Cache API），core 斷線時顯示快取內容與「離線」表情。
- face-app 與 body-app 共用的程式碼放 `web-shared/`，型別一律來自 `protocol/`，避免複製貼上。
- **每個子專案都有自己的 `CLAUDE.md`**（範圍、介面、指令、待辦清單）。在某個子專案工作時，先讀該檔；只改自己子專案的檔案，需要改到別的子專案的介面時（特別是 `protocol/`），先告知使用者。

### 連接埠

| 服務 | 埠 | 綁定 |
|------|----|------|
| core | 8000 | 0.0.0.0（手機/平板要連） |
| model-server | 8001 | 127.0.0.1（只給 core） |
| hardware | 8002 | 127.0.0.1（只給 core） |
| face-app 開發伺服器 | 5173 | 代理 /ws、/api 到 core |
| body-app 開發伺服器 | 5174 | 代理 /ws、/api 到 core |

## 目前進度與常用指令

所有子專案的骨架都已建立、可執行並通過測試，功能大多仍是佔位實作（Echo 模型、Mock 硬體、CSS 佔位表情）。各子專案的待辦清單在各自的 `CLAUDE.md`。

| 子專案 | 狀態 |
|--------|------|
| `protocol/` | ✅ 狀態快照、hello/touch/text_input/ping、welcome/state/pong/error、硬體指令 led/motion/stop |
| `core/` | ✅ 狀態管理、WebSocket 廣播、REST API、Brain（Echo 佔位模型）、測試 |
| `web-shared/` | ✅ `useJarvis`（握手/心跳/重連/快取）、`useWakeLock` |
| `face-app/` | 🟡 骨架：CSS 佔位表情、離線臉、PWA |
| `body-app/` | 🟡 骨架：狀態徽章、時鐘、字幕、文字輸入、tap 觸控、PWA |
| `model-server/` | 🟡 骨架：OpenAI 風格 API、Echo 佔位後端、後端註冊表 |
| `hardware/` | 🟡 骨架：`/commands` API、Mock 驅動 |

```powershell
# Python 服務：各自在子專案資料夾內建立 .venv（core、hardware 需另外安裝 ..\protocol）
cd core; python -m venv .venv; .venv\Scripts\python -m pip install -e ..\protocol -e ".[dev]"
.venv\Scripts\uvicorn jarvis_core.main:app --reload --host 0.0.0.0 --port 8000
.venv\Scripts\python -m pytest

# 前端（在根目錄，npm workspace）
npm install
npm run dev:face        # 或 npm run dev:body
npm run typecheck
npm run build           # 產生 face-app/dist、body-app/dist，由 core 托管於 /face、/body

# protocol：修改後重新產生 schema 與 TS 型別（在 protocol/ 下）
..\core\.venv\Scripts\python -m jarvis_protocol.export_schema; npm run gen:ts; npm run check
```

- `protocol/schema/` 與 `protocol/ts/` 是自動產生的檔案，**不要手動修改**，但要提交到版本控制。
- 協定有不相容變更時，將 `PROTOCOL_VERSION` 加 1；core 會拒絕版本不符的客戶端。
- WebSocket 流程：連線 → 客戶端送 `hello`（宣告 role）→ core 回 `welcome`（含快照）→ 之後 core 每次狀態變更都廣播 `state`。

## 關鍵設計要點

- **狀態驅動**：core 維護機器人全域狀態（例：`idle`、`listening`、`thinking`、`speaking`、`sleeping`、`offline`），透過 WebSocket 廣播；臉部依狀態切換表情，身體依狀態更新面板。
- **感測器在瀏覽器端**：麥克風與攝影機使用手機/平板內建裝置，透過 `getUserMedia` 擷取後串流至 core（WebSocket 二進位或 WebRTC）。
  - 注意：`getUserMedia` 需要 **HTTPS 安全環境**（localhost 除外），區域網路部署須準備自簽憑證或本地 CA（如 mkcert），並在裝置上信任。
- **觸控**：平板/手機的觸控事件以 `protocol/` 定義的事件格式送回 core。
- **實體動作**：core 依狀態或 AI 決策發送指令給 `hardware/`。
- **裝置常駐**：前端以 PWA 全螢幕（kiosk）模式運行，需處理螢幕常亮（Wake Lock API）、自動重連。

## 尚未決定的事項

開發時遇到以下問題，請先詢問使用者，不要自行假設；決定後記錄到 `docs/decisions.md`：

- 小電腦硬體（Mini PC / Jetson / Raspberry Pi…）→ 影響本地模型大小與推論引擎選擇
- AI 模型來源：純本地、純雲端或混合 → 目前先建立可切換的架構
- 音訊/影像串流方式：WebSocket 二進位 vs WebRTC
- 實體動作的硬體與 MCU
- 喚醒方式（喚醒詞、觸控、人臉偵測）

## 開發慣例

- 文件與註解使用**繁體中文**；程式碼識別字使用英文。
- Python：使用虛擬環境（venv 或 uv），型別標註、Pydantic 模型。
- 前端：TypeScript strict mode。
- Python 子專案各自管理 venv 與相依套件；前端透過根目錄 npm workspace 管理。
- 開發環境為 Windows 11；部署目標為小電腦（作業系統待定），撰寫腳本時注意跨平台。
