# core — AI 主服務（大腦）

先讀根目錄 `CLAUDE.md` 了解整體架構；本檔只描述 core。啟動、測試、檔案結構見 `README.md`。

## 範圍

- 擁有機器人全域狀態（`StateManager`），透過 `/ws` 廣播給 face-app / body-app
- 協調對話：接收文字/觸控/（之後）音訊影像 → 呼叫 model-server → 更新狀態 → 視需要呼叫 hardware
- 托管 `face-app/dist`（/face）與 `body-app/dist`（/body）
- **不在 core 內跑模型推論**，一律透過 `ModelClient` 呼叫 model-server

## 對外介面

- 前端：WebSocket `/ws` + REST `/api/*`，格式定義在 `protocol/`（先改 protocol 再改這裡）
- model-server：`http://127.0.0.1:8001`，OpenAI 風格 API（見 `model-server/CLAUDE.md`）
- hardware：`http://127.0.0.1:8002/commands`，格式 `jarvis_protocol.HardwareCommand`

## 待辦

- [ ] `HttpModelClient`：呼叫 model-server `/v1/chat/completions`，取代 `EchoModelClient`；保留對話歷史/系統提示
- [ ] `HardwareClient`：狀態變化時送出燈光/動作指令（例如 thinking → 呼吸燈）
- [ ] 音訊輸入：接收前端麥克風串流 → STT → `Brain.handle_text`（串流格式待決定，需先在 protocol 定義）
- [ ] TTS：產生語音並送到前端播放；speaking 長度改由實際音訊長度決定
- [ ] 視覺：接收鏡頭影格 → 人臉偵測 → 喚醒/表情反應
- [ ] 記憶與工具呼叫（天氣、行事曆等，供 body-app 面板使用）
- [ ] 設定檔與服務啟動腳本（部署到小電腦）
