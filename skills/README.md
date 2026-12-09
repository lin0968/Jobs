# skills — Ssun JOBS 技能倉庫

這裡放機器人會的「技能」。每個技能是一個資料夾：`SKILL.md` 告訴模型**何時、如何**使用，
`tools/*.json` 描述可執行的工具（OpenAI function-calling 相容），`scripts/` 是工具實作。
agent（Rust 本機程式）啟動時掃描本資料夾載入所有技能，以子程序執行工具。

**規格：[SPEC.md](SPEC.md)（agent 與技能之間的契約，必讀）**；工具可回傳的卡片格式見 [docs/protocol.md](../docs/protocol.md) §4。

## 技能一覽

| 技能 | 工具 | 旗標 | 回傳卡片 |
|---|---|---|---|
| `weather` | `weather_forecast(city, day?)` | — | `weather` |
| `alarm` | `alarm_set(time, day?, label?)` | — | `quick_done` |
| | `alarm_list()` | — | `info` |
| | `alarm_cancel(id)` | — | `quick_done` |
| `smart-home` | `home_device_set(device, room?, power?, value?, mode?)` | — | `device` |
| | `home_device_status(room?, device?)` | — | `info` |
| | `home_all_off()` | `confirm` | `info` |
| `research-report` | `report_create(topic)` | `long_running` | `info`（＋ progress 事件） |
| `system-info` | `system_info()` | — | `info` |
| | `system_open_app(name)` | `platforms: [windows]` | `quick_done` |
| `ui-navigation` | （無；說明內建工具 `ui_navigate` 的使用時機） | — | — |

`_template/` 是建立新技能用的範本（validate 以範本模式檢查，agent 不會載入以 `_` 開頭的資料夾）。

> agent 另外提供兩個內建工具（不在本倉庫定義）：`ui_navigate(target, app_id?)` 與 `skill_read(name)`。
> 技能的工具不可與它們同名。

## 開發環境

```powershell
# Windows（PowerShell），在 skills/ 下
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python scripts\validate.py
.venv\Scripts\python -m pytest
```

```bash
# Linux / macOS，在 skills/ 下
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python scripts/validate.py
.venv/bin/python -m pytest
```

也可以在 repo 根目錄執行 `python skills/scripts/validate.py` 與 `python -m pytest skills`。
CI（`.github/workflows/ci.yml`）在 Windows、Linux、macOS 上跑同樣兩個指令。所有測試都必須能**離線**執行。

## 寫一個新技能

1. 複製範本：`skills/_template/` → `skills/<技能名>/`（kebab-case，例如 `music-player`）。
2. 編輯 `SKILL.md`：
   - frontmatter 的 `name` 改成資料夾名；`description` 寫清楚「使用者說什麼時該用」（模型只看得到這段來決定要不要用）。
   - 本文寫給模型看：什麼時候用、用哪個工具、參數怎麼換算、回答風格、失敗時怎麼說。
3. 工具定義：把 `tools/my_skill_example.json` 改名為 `tools/<工具名>.json`，檔名必須等於 `name`
   （snake_case、全域唯一，建議以技能名開頭）。
   - 不可逆（刪檔、關機、付款）、對外（送訊息）或批次（一次關所有家電）→ `"confirm": true`，並寫 `confirm_template`（`{參數名}` 會被代入）；單一、可復原的明確操作（調一台冷氣）不需要確認。
   - 會跑很久、要顯示進度 → `"long_running": true`，執行中輸出 `progress` 事件。
4. 實作 `scripts/*.py`（以 `_template/scripts/example.py` 為骨架）：
   - 從 stdin 讀**一行**參數 JSON；stdout 輸出 JSON Lines，**最後一行**是 `{"type": "result", ...}`。
   - 開頭 `sys.stdout.reconfigure(encoding="utf-8")`（Windows 預設不是 UTF-8）；讀 stdin 用 `sys.stdin.buffer` 以 UTF-8 解碼。
   - 預期中的失敗回 `{"type":"result","ok":false,"error":"…","retryable":…}`，不要讓程式丟例外結束。
   - 需要存檔時寫到 `$JOBS_DATA_DIR`（技能專屬資料夾），不要寫進技能資料夾。
   - 卡片 `card` 只放**真實結果**；例如設備沒有回報時，`device` 卡的 `confirmed` 必須是 `false`。
   - 優先用 Python 標準函式庫；需要第三方套件時在技能內放 `requirements.txt` 並在 `SKILL.md` 說明。
5. 測試：`tests/test_*.py`，用 `skills/conftest.py` 提供的 `run_tool` fixture 以子程序執行工具：

   ```python
   SKILL_DIR = Path(__file__).resolve().parents[1]

   def test_something(run_tool):
       run = run_tool(SKILL_DIR, "my_tool", {"x": 1}, env={"MY_MOCK": "1"})
       assert run.result["ok"] is True
       assert run.card["kind"] == "info"
   ```

   `run_tool` 會讀工具定義的 `exec`、設好 `JOBS_*` 環境變數（每個測試一個獨立的 `JOBS_DATA_DIR`），
   並檢查輸出符合協定。需要網路的工具要提供 mock 模式（參考 `weather` 的 `JOBS_WEATHER_MOCK`）。
6. 執行 `validate.py` 與 `pytest`，兩者都通過才送 PR。

## 手動測試工具

工具就是普通的程式：把參數 JSON 一行寫進 stdin 即可。在技能資料夾內執行（agent 也以技能資料夾為工作目錄）。
沒設定 `JOBS_DATA_DIR` 時，工具會寫到技能資料夾下的 `.data/`（已列入 `.gitignore`）。

**PowerShell**（Windows PowerShell 5.1 預設用 ASCII 傳給外部程式，中文會變成 `?`，先設定 `$OutputEncoding`）：

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
cd skills\weather
$env:JOBS_WEATHER_MOCK = "1"
'{"city": "高雄", "day": "tomorrow"}' | ..\.venv\Scripts\python scripts\forecast.py
Remove-Item Env:JOBS_WEATHER_MOCK

cd ..\alarm
$env:JOBS_DATA_DIR = "$env:TEMP\jobs-alarm"
'{"time": "07:00", "day": "tomorrow", "label": "起床"}' | ..\.venv\Scripts\python scripts\alarm.py set
'{}' | ..\.venv\Scripts\python scripts\alarm.py list
```

**bash**（Linux / macOS / Git Bash）：

```bash
cd skills/smart-home
echo '{"room": "客廳", "device": "冷氣", "value": 26}' | JOBS_DATA_DIR=/tmp/jobs-home python3 scripts/home.py set
echo '{}' | JOBS_DATA_DIR=/tmp/jobs-home python3 scripts/home.py status

cd ../research-report
echo '{"topic": "電動車市場"}' | JOBS_REPORT_STEP_DELAY=0 JOBS_DATA_DIR=/tmp/jobs-report python3 scripts/report.py
```

注意 `exec.args`：同一支腳本提供多個工具時（`alarm.py set|list|cancel`、`home.py set|status|all_off`），
手動執行要自己帶上 `tools/<工具名>.json` 中 `exec.args` 的參數。

## 平台規則

- 能跨平台就跨平台：Windows、Linux、macOS（agent 執行的小電腦作業系統尚未決定）。
- 路徑用 `os.path` / `pathlib`，不要寫死 `\` 或 `/`；文字檔一律 UTF-8。
- 只能在特定系統執行的功能（呼叫 Windows API、`os.startfile`…），在工具或技能的 `platforms` 正確填寫，
  agent 會在其他平台略過它；腳本內仍要再檢查 `sys.platform` 並回傳清楚的錯誤。範例：`system-info` 的 `system_open_app`。
- 會在主機上執行程式或指令的工具必須用白名單，絕不把模型給的字串直接當指令執行。
- 直譯器路徑由 agent 決定（Windows `python`、Linux/macOS `python3`），技能內不要寫死。
- 平台限定的測試用 `pytest.mark.skipif(sys.platform != "win32", ...)` 標記。

## 環境變數（agent 提供）

| 變數 | 說明 |
|---|---|
| `JOBS_SKILL_DIR` | 技能資料夾絕對路徑 |
| `JOBS_DATA_DIR` | 該技能專屬、可寫入的資料夾 |
| `JOBS_LOCALE` | 例如 `zh-TW` |
| `JOBS_PLATFORM` | `windows` / `linux` / `macos` / … |
