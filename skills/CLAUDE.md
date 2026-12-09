# skills/ — 技能倉庫

## 範圍

- 只改 `skills/` 內的檔案。agent（Rust，`agent/`）負責載入與執行技能；web-ui 負責顯示卡片；本資料夾不碰它們。
- 本倉庫內容：技能資料夾（`SKILL.md` + `tools/*.json` + `scripts/` + `tests/`）、`schema/`（JSON Schema）、
  `scripts/validate.py`（CI 驗證）、`_template/`（新技能範本）、`conftest.py`（共用測試 fixture `run_tool`）。

## 契約（必須遵守）

- **[SPEC.md](SPEC.md) 是 agent ⇄ 技能的契約，具約束力。** 不可自行修改其語意；需要變更（新增環境變數、事件類型、欄位…）
  時，先告知使用者並與 agent 負責人協調，兩邊同時更新。`schema/*.json` 必須與 SPEC.md 一致。
- 工具回傳的 `card` 格式以 [docs/protocol.md](../docs/protocol.md) §4 為準（真正來源是 Rust crate `jobs-protocol`）。
  卡片只能反映真實結果：設備沒回報 → `device.confirmed=false`；功能是佔位實作 → 在 `content` 與卡片如實說明。
- 不可逆、對外或批次的工具設 `confirm: true`；單一、可復原的明確操作不需要確認（詳見 SPEC.md §5）。工具名全域唯一、snake_case，且不可與 agent 內建工具 `ui_navigate`、`skill_read` 同名。
- 工具腳本：只用標準函式庫（除非必要）、跨平台、UTF-8、stdin 一行 JSON、stdout JSON Lines 最後一行 `result`、
  預期中的錯誤回 `ok:false` 而不是丟例外。每個工具至少一個可離線執行的測試。

### 對 SPEC 未明定之處的解讀（validate / schema 採用）

- frontmatter 只允許 SPEC 列出的鍵，外加 Agent Skills 常見的 `license`、`metadata` 與 `x-*`（擋拼字錯誤）。
- 工具定義 `description` 視為必要；允許 `$schema` 鍵（給編輯器用，agent 忽略）；其他未知鍵一律拒絕。
- `exec.entry` 必須是技能資料夾內的相對路徑；`requires.runtimes` 若有宣告，必須涵蓋所有工具的 runtime。
- 工具 `platforms` 若不是技能 `platforms` 的子集只發警告。
- 名稱以 `_` 或 `.` 開頭的資料夾與 `schema/`、`scripts/` 不是技能；`_template/` 以範本模式檢查。
- 卡片的 `value`（`quick_done`、`device`）一律輸出字串（例如 `"26"`、`"07:00"`）。
- 多個工具共用一支腳本時以 `exec.args` 指定子指令（例如 `alarm.py set`）。

## 常用指令（在 skills/ 下）

```powershell
python -m venv .venv; .venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python scripts\validate.py     # 驗證所有技能（--strict 時警告也算失敗）
.venv\Scripts\python -m pytest               # 全部測試（也可在 repo 根目錄：python -m pytest skills）
.venv\Scripts\python -m pytest weather       # 單一技能
```

手動測試工具：見 README.md「手動測試工具」。

## 技能狀態

| 技能 | 狀態 |
|---|---|
| `weather` | ✅ Open-Meteo（免金鑰），內建台灣縣市座標；`JOBS_WEATHER_MOCK=1` 離線假資料 |
| `alarm` | 🟡 記錄鬧鐘到 `$JOBS_DATA_DIR/alarms.json`；**響鈴由 agent 負責（尚未實作）** |
| `smart-home` | 🟡 mock 驅動（含永不回報的 `mock_noack` 示範）；驅動介面見 `smart-home/references/drivers.md` |
| `research-report` | 🟡 進度事件與檔案輸出完成；報告內容是範本，尚未由 LLM 撰寫 |
| `system-info` | ✅ 跨平台系統資訊；`system_open_app` 僅 Windows、白名單 |
| `ui-navigation` | ✅ 只有 SKILL.md，說明內建 `ui_navigate` 的使用規則 |

## 待辦

- [ ] alarm：與 agent 協調響鈴機制（agent 讀 `alarms.json` 排程，或 SPEC 增加「排程事件」）；支援倒數計時（「10 分鐘後」）與重複鬧鐘。
- [ ] smart-home：實作 `home_assistant` 驅動（REST）與 `mqtt` 驅動；設備清單的設定 UI（目前靠 `$JOBS_DATA_DIR/devices.json` 覆蓋）。
- [ ] research-report：接上 model-server 撰寫內容——工具需要知道模型位址，屬 SPEC 變更（例如新增 `JOBS_MODEL_BASE_URL`），需與 agent 協調。
- [ ] weather：「後天」以後的預報、以裝置所在地作為預設城市（需要 agent 提供位置）。
- [ ] ui-navigation：若 camera 應用支援指定房間／鏡頭，補充 `ui_navigate` 參數說明。
- [ ] 更多技能：音樂播放、提醒事項、行事曆、新聞、計時器。
- [ ] 視需要把各腳本重複的協定樣板（emit / read_params / ToolError）抽成可選用的共用模組（目前刻意保持每個技能自給自足）。
