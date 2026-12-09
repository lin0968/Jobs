# 技能規格（Skill + Tool Spec v1）

技能倉庫採用 **Agent Skills（`SKILL.md`）** 格式描述「何時、如何做某件事」，並以 **OpenAI function-calling 相容的 JSON Schema** 描述可執行的工具。agent（Rust 本機程式）在啟動時掃描本資料夾載入所有技能。

## 1. 目錄結構

```
skills/
├─ SPEC.md                    本文件
├─ schema/
│  ├─ skill.schema.json       SKILL.md frontmatter 的 JSON Schema
│  └─ tool.schema.json        tools/*.json 的 JSON Schema
├─ scripts/validate.py        驗證所有技能（CI 會跑）
└─ <skill-name>/              資料夾名 = 技能名（kebab-case）
   ├─ SKILL.md                必要：frontmatter + 給模型看的說明
   ├─ tools/<tool_name>.json  可選：工具定義（0 個以上）
   ├─ scripts/                可選：工具實作
   ├─ tests/                  可選：工具測試
   └─ references/             可選：模型需要時才讀的額外文件
```

## 2. SKILL.md

```markdown
---
name: weather                       # 必要，等於資料夾名，kebab-case
description: 查詢天氣預報…           # 必要，模型據此判斷何時使用（≤ 1024 字）
version: 0.1.0                      # 必要，semver
platforms: [windows, linux, macos, android, ios]   # 可選，預設全部；系統功能類技能只列支援的
requires:                           # 可選
  runtimes: [python]                # 工具需要的執行環境
  env: [OPENWEATHER_API_KEY]        # 需要的環境變數（缺少時技能停用並記錄警告）
tags: [info]                        # 可選
---

# 天氣

（以下是給模型的使用說明：什麼情況用、用哪個工具、回答風格、範例…）
```

載入策略（漸進揭露）：agent 一律把每個技能的 `name` + `description` 放進系統提示；只有在模型決定使用某技能時，才把該 `SKILL.md` 本文載入上下文（透過內建工具 `skill_read(name)`）。工具定義則一律註冊給模型。

## 3. 工具定義 `tools/<tool_name>.json`

```jsonc
{
  "name": "weather_forecast",           // 必要，全域唯一，snake_case，建議以技能名開頭
  "description": "取得某城市某天的天氣預報",
  "parameters": {                        // 必要，JSON Schema（object）
    "type": "object",
    "properties": {
      "city": { "type": "string", "description": "城市名稱，例如 高雄" },
      "day":  { "type": "string", "enum": ["today", "tomorrow"] }
    },
    "required": ["city"]
  },
  "exec": {                              // 必要
    "runtime": "python",                 // "python" | "node" | "bin"
    "entry": "scripts/forecast.py",      // 相對於技能資料夾；runtime=bin 時為可執行檔
    "args": [],                          // 可選：額外命令列參數
    "timeout_ms": 15000                  // 可選，預設 30000
  },
  "confirm": false,                      // 可選：true → 執行前 agent 先顯示 UI-09 確認卡
  "confirm_template": "確定要{action}嗎？", // 可選：確認卡問題，{x} 以參數代入
  "long_running": false,                 // 可選：true → 顯示 UI-12 working 卡，接受 progress 事件
  "platforms": ["windows", "linux", "macos"]  // 可選，覆蓋技能層級設定
}
```

`runtime` 對應的直譯器由 agent 設定決定（例如 Windows 上 `python` → `python.exe`，Linux/macOS → `python3`），技能本身不寫死路徑。

## 4. 執行協定（agent ⇄ 工具程序）

1. agent 以技能資料夾為工作目錄啟動程序，環境變數加上：
   `JOBS_SKILL_DIR`（技能資料夾絕對路徑）、`JOBS_DATA_DIR`（該技能專屬、可寫入的資料夾）、`JOBS_LOCALE`（例如 `zh-TW`）、`JOBS_PLATFORM`。
2. agent 把**參數 JSON 一行**寫入 stdin 後關閉 stdin。
3. 工具在 stdout 以 **JSON Lines** 回報事件，最後一行必須是 `result`：

```jsonc
{"type": "progress", "progress": 0.72, "step": "正在撰寫報告內容"}   // 可選、可多次；progress 可為 null（不確定進度）
{"type": "log", "level": "info", "message": "…"}                      // 可選，寫入 agent 日誌
{"type": "result", "ok": true, "content": "給模型看的結果文字或 JSON", "card": { "kind": "weather", … }}
{"type": "result", "ok": false, "error": "無法連線到氣象服務", "retryable": true}
```

- `card` 可選，格式同 `docs/protocol.md` 的 Card；agent 會把它顯示在畫面上（不經模型改寫），確保「完成」類畫面只來自工具真實回傳。
- `device` 卡的 `confirmed` 必須反映設備是否真的回報成功。
- stderr 只當日誌；逾時 agent 會終止程序並視為失敗（`retryable: true`）。
- 結束碼非 0 且沒有 `result` 行 → 視為失敗。

## 5. 撰寫原則

- 能跨平台就跨平台：優先用 Python 標準函式庫；需要第三方套件時在技能內放 `requirements.txt` 並於 SKILL.md 說明。
- 只能在特定系統執行（例如呼叫 Windows API）的技能，必須正確填寫 `platforms`；agent 會在其他平台略過它。
- 需要確認（`confirm: true`）的工具：**不可逆**（刪檔、關機、付款）、**對外**（送訊息、發布、分享）、或**批次**（一次影響多台設備或多筆資料，例如「關閉所有家電」）。
  使用者明確下達、可以再改回來的**單一**操作（例如把客廳冷氣調到 26 度、關掉一盞燈、取消一個鬧鐘）不需要確認，避免每句話都要多按一次。
- 每個工具至少一個可離線執行的測試（`tests/`），CI 用 `python skills/scripts/validate.py` 與 `pytest skills` 檢查。
