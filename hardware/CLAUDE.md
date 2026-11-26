# hardware — 實體動作控制

先讀根目錄 `CLAUDE.md`。

## 範圍

- 接收 core 的指令，驅動燈光、馬達等實體動作
- 只給 core 呼叫，預設綁 `127.0.0.1:8002`
- **實體硬體與 MCU 尚未決定**，實作具體驅動前先問使用者

## 介面

- `GET /health` → `{status, driver}`
- `POST /commands`，body 為 `jarvis_protocol.HardwareCommand`：`led` / `motion` / `stop`
  - 定義在 `protocol/src/jarvis_protocol/hardware.py`；要新增指令先改 protocol

## 結構

- `src/jarvis_hardware/drivers.py`：`Driver` 介面、`MockDriver`（只記錄指令）、`make_driver`
- `src/jarvis_hardware/main.py`：FastAPI 服務與設定（`JARVIS_HW_*`，見 `.env.example`）
- 之後若需要 MCU 韌體（ESP32/Arduino），放在 `hardware/firmware/`

## 指令（在 hardware/ 下）

```powershell
python -m venv .venv; .venv\Scripts\python -m pip install -e ..\protocol -e ".[dev]"
.venv\Scripts\uvicorn jarvis_hardware.main:app --reload --port 8002
.venv\Scripts\python -m pytest
```

## 待辦

- [ ] 決定硬體（伺服馬達、LED 燈條、MCU）與接線，記錄於 `docs/`
- [ ] `SerialDriver`（pyserial ↔ MCU）與 MCU 韌體、通訊格式
- [ ] 定義實際的部位（part）與動作（action）清單，必要時在 protocol 改成列舉
- [ ] 安全機制：動作逾時、`stop` 緊急停止、限位
