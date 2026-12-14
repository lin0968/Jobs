# 系統架構

```
 ┌──────────────── 任何裝置的瀏覽器（PWA）─────────────────┐
 │ web-ui                                                │
 │  ?role=body 腹部螢幕（Ssun JOBS UI-01～UI-13）          │
 │  ?role=face 頭部螢幕（表情）                             │
 │  麥克風／鏡頭擷取、TTS 播放、觸控 → 語意動作              │
 └───────────────┬───────────────────────────────────────┘
                 │ WebSocket /ws（UiSnapshot、capture、PCM 音訊）
                 │ HTTP /api（影格、TTS 音檔、狀態）
 ┌───────────────▼──────────── 本機電腦 ─────────────────────────────┐
 │ agent（Rust，0.0.0.0:8000）                                       │
 │  jobs-agent：HTTP/WS 伺服器、托管 web-ui、進程管理                 │
 │     （啟動與監控 model-server、kiosk 瀏覽器）                      │
 │  jobs-core（外掛式 runtime，參考 DeepSeek Harness）                │
 │     Router（規則快速意圖）→ AgentLoop（工具呼叫迴圈）                │
 │     ToolRegistry ← SkillLoader（skills/）＋內建工具 ui_navigate…    │
 │     LlmProvider / SpeechProvider（OpenAI 相容）                    │
 │     Conversation 狀態機 → UiSnapshot                               │
 │     SessionLog（JSONL）                                            │
 └───────┬────────────────────────────────────┬─────────────────────┘
         │ OpenAI 相容 HTTP                     │ 子程序 + JSONL（stdin/stdout）
 ┌───────▼─────────────────────┐      ┌───────▼──────────────────────┐
 │ model-server（Python）       │      │ skills/<name>/                │
 │  /v1/chat/completions        │      │  SKILL.md + tools/*.json      │
 │  /v1/audio/transcriptions    │      │  scripts/（Python…）          │
 │  /v1/audio/speech            │      └──────────────────────────────┘
 │  後端：vLLM / llama.cpp /     │
 │  Ollama / faster-whisper /   │
 │  雲端（DeepSeek、RunPod…）    │
 └─────────────────────────────┘
```

## 原則

1. **畫面由 agent 決定**：web-ui 只呈現 `UiSnapshot`（見 [protocol.md](protocol.md)）。
2. **不假裝成功**：「完成」類卡片只能來自工具的真實回傳（`result.card`）；設備沒有回報時顯示「指令已送出」。
3. **模型可以替換**：agent 只依賴 OpenAI 相容 API；硬體不夠時，把 `llm.base_url` 改成雲端服務即可。
4. **技能與語言無關**：任何能讀 stdin、寫 stdout 的程式都可以當工具；只能在特定系統執行的技能要標註 `platforms`。
5. **跨平台**：web-ui 能在任何瀏覽器執行；agent 與 model-server 支援 Windows/Linux/macOS；agent 的 core 保持可嵌入行動 App。

## 連接埠

| 服務 | 埠 | 綁定 |
|---|---|---|
| agent | 8000 | 0.0.0.0（手機、平板要連線） |
| model-server | 8001 | 127.0.0.1（只給 agent；雲端部署時加上 API key） |
| web-ui 開發伺服器 | 5173 | 將 /ws、/api 代理到 agent |

## 一段對話的資料流

1. 使用者點球，或啟用前景語音喚醒並通過關鍵詞與聲紋檢查（見 `docs/protocol.md` §5.3） → `ui_action: wake` → agent 切到 `listening`，送 `capture{mic:true}`。
2. web-ui 上傳 PCM，VAD 判定說完 → `audio_end` → agent 呼叫 STT → `thinking`（字幕＝辨識結果）。
3. Router 先比對規則（例如「回主畫面」），沒有符合的就交給 AgentLoop：LLM 加上工具呼叫。
4. 工具若標註 `confirm` → `confirming`（UI-09）；標註 `long_running` → `working`（UI-12）；失敗 → `error`（UI-10）。
5. 結果 → `responding`（card）＋ TTS `play_audio` → 播放完 → `follow_up`（UI-11）→ 逾時回 `idle`。
