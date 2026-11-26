# 設計決策紀錄

做出新決定時，從「待決定」移到「已決定」並註明日期與理由。

## 已決定

| 日期 | 決定 | 理由 |
|------|------|------|
| 2026-11-26 | 後端使用 Python + FastAPI | AI 生態完整，WebSocket 支援好 |
| 2026-11-26 | 前端使用 React + TypeScript + Vite PWA，以 npm workspace 管理 | PWA 可離線快取、全螢幕常駐；workspace 讓兩個 App 共用程式碼與型別 |
| 2026-11-26 | 麥克風/攝影機使用手機與平板內建裝置 | 不需額外 USB 裝置；代價是區網必須用 HTTPS |
| 2026-11-26 | 通訊格式以 `protocol/` 的 Pydantic 模型為唯一來源，產生 JSON Schema 與 TS 型別 | 前後端型別一致，避免手動同步 |
| 2026-11-26 | core / model-server / hardware 為三個獨立服務（8000 / 8001 / 8002），前端只連 core | 模型與硬體可獨立替換、獨立重啟 |
| 2026-11-26 | model-server 對 core 提供 OpenAI 風格 API | 可直接替換為雲端或其他相容服務 |

## 待決定

- 小電腦硬體（Mini PC / Jetson / Raspberry Pi）
- AI 模型來源：本地 / 雲端 / 混合；本地推論引擎
- 音訊/影像串流方式：WebSocket 二進位 vs WebRTC
- 實體動作硬體與 MCU
- 喚醒方式（喚醒詞、觸控、人臉偵測）
- 小電腦作業系統、部署方式（systemd / Docker）
