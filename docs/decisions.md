# 設計決策紀錄

做出新決定時，從「待決定」移到「已決定」，並寫上日期與理由。

## 已決定

| 日期 | 決定 | 理由 |
|------|------|------|
| 2026-12-09 | 專案改為四個部分：`web-ui`、`agent`、`model-server`、`skills`，放在同一個 monorepo（GitHub `lin0968/Jobs`） | 多人協作時共用協定與 CI，用 CODEOWNERS 劃分負責範圍 |
| 2026-12-09 | 本機程式（agent）使用 Rust，不在本機跑模型；架構參考 DeepSeek Harness 的外掛式 runtime（agent loop、router、工具註冊表、session log 都可抽換） | 單一執行檔、資源占用低，可交叉編譯到 Windows/Linux/macOS/ARM |
| 2026-12-09 | agent 拆成 `jobs-core`（與平台無關的函式庫，使用 rustls）與 `jobs-agent`（伺服器執行檔） | 之後可把 core 嵌入 Android/iOS App（Tauri 2 mobile / uniffi）；目前以桌面電腦為主 |
| 2026-12-09 | 通訊協定的唯一來源是 Rust crate `jobs-protocol`，匯出 JSON Schema 到 `protocol/schema/`，web-ui 再由 Schema 產生 TypeScript 型別 | agent 與 UI 的型別一致，不必手動同步 |
| 2026-12-09 | 畫面完全由 agent 推送的 `UiSnapshot` 決定，web-ui 不自行推論狀態 | 「後端控制畫面」；也落實 UI 規格中「不假裝成功」的規則 |
| 2026-12-09 | web-ui 採用 React + TypeScript + Vite PWA，由 agent 托管靜態檔並負責啟動 kiosk 瀏覽器 | 一份程式就能在桌面、Android、iPhone 的瀏覽器上執行 |
| 2026-12-09 | web-ui 以 `?role=body`（腹部螢幕，照 PDF 實作）與 `?role=face`（頭部螢幕，先做表情佔位）區分 | PDF 只定義腹部螢幕 |
| 2026-12-09 | model-server 用 Python FastAPI 實作 OpenAI 相容閘道（LLM／STT／TTS），後端可切換 vLLM、llama.cpp、Ollama 或雲端服務（DeepSeek、OpenAI、RunPod） | 本地推論生態以 Python 為主；agent 只依賴 OpenAI 相容 API，因此可以直接改用雲端 |
| 2026-12-09 | 技能使用 Agent Skills（`SKILL.md`）格式，工具用 OpenAI function-calling JSON Schema 描述，以子程序加上 JSONL 協定執行 | 格式通用、與語言無關；`platforms` 欄位可標出只能在特定系統執行的技能 |
| 2026-12-09 | 舊的小賈維斯（LocalChat）與舊假維斯骨架只作為參考，不直接沿用 | 依使用者指示重新設計 |
| 2026-12-14 | 會員以帳號、信箱或手機登入，對話與影格依會員及裝置區隔。開發環境直接顯示會員登入頁，開放註冊，停用瀏覽器 Basic 驗證。重設只比對帳號與註冊信箱，知道這兩項資料即可改密碼 |
| 2026-12-14 | 保留觸控喚醒，在主畫面的 Web Worker 內使用 Zipformer 辨識可自訂的喚醒詞、CAM++ 產生聲紋特徵。主程式隨附兩套模型。 | 每台裝置主動啟用，無需外部推論服務，待機音訊留在裝置。 |
| 2026-12-14 | 每位會員可管理三筆聲紋，由 Agent 比對特徵。刪除最後一筆後僅需說出喚醒詞。 | 跨裝置沿用聲紋，避免把其他裝置錄製的向量下發至瀏覽器。 |

## 待決定

- 人臉偵測喚醒
- 區域網路的 HTTPS 方案（mkcert／本地 CA）：`getUserMedia` 需要 HTTPS
- 影像串流方式：目前是定時上傳 JPEG，之後可能改用 WebRTC
- 部署目標的小電腦硬體與作業系統
- 智慧家電要接哪個實際後端（Home Assistant、MQTT…）
