# 家電驅動介面

`scripts/drivers.py` 定義了一個很小的驅動介面，讓工具程式（`scripts/home.py`）不必知道設備實際怎麼被控制。

## 設備清單（devices.json）

```jsonc
{
  "version": 1,
  "drivers": {                       // 各驅動的設定（傳給 Driver 建構子的 config）
    "home_assistant": { "base_url_env": "HOME_ASSISTANT_URL", "token_env": "HOME_ASSISTANT_TOKEN" }
  },
  "devices": [
    {
      "id": "living_ac",             // 唯一 id（state.json 的鍵）
      "room": "客廳", "name": "冷氣", "aliases": ["空調"],
      "type": "ac",
      "icon": "ac",                  // device 卡的 device_icon：ac | light | fan | tv | generic
      "driver": "mock",              // 使用哪個驅動（DRIVERS 的鍵）
      "value": { "label": "溫度", "unit": "°C", "min": 16, "max": 30, "step": 1 },   // 可省略：沒有可調數值
      "modes": { "cool": "冷房模式" },                                               // 可省略：沒有模式
      "extra_attrs": [{ "icon": "fan_auto", "label": "自動風量" }],                  // 開機時附加在卡片 attrs
      "default_state": { "power": false, "value": 26, "mode": "cool" }
      // 真實後端需要的欄位（例如 "entity_id": "climate.living_room"）直接加在這裡，由驅動讀取
    }
  ]
}
```

## 介面

```python
class Driver:
    name = "mock"                                   # 註冊名稱，對應 devices.json 的 driver
    def __init__(self, config: dict, store: StateStore): ...
    def apply(self, device: dict, desired: dict) -> DriverResult: ...
    def read(self, device: dict) -> dict | None: ...

@dataclass
class DriverResult:
    acknowledged: bool   # 設備是否真的回報成功
    state: dict          # 設備回報的狀態；未確認時為送出的期望狀態
    message: str = ""
```

- 狀態 dict：`{"power": bool, "value": number | None, "mode": str | None}`。
- `apply` 收到的是**完整的期望狀態**（目前狀態合併本次變更），不是差異。
- **`acknowledged=True` 的唯一條件是設備（或其閘道）回報新狀態已生效。** 只是 HTTP 200 或 publish 成功不算；
  應該再讀一次狀態或等待狀態主題回報，相符才算確認。工具據此填 `device` 卡的 `confirmed`。
- 無法送出指令（連線失敗、認證錯誤）時 raise `DriverError(message, retryable)`，工具會回 `ok: false`。
- `read` 回傳 `None` 表示狀態未知（例如紅外線遙控這種單向設備）。

## 內建驅動

| 名稱 | 狀態 | 說明 |
|---|---|---|
| `mock` | 可用 | 狀態存在 `$JOBS_DATA_DIR/state.json`，永遠確認 |
| `mock_noack` | 可用 | 只記錄送出的指令（`pending`），永遠不確認 → `confirmed: false` |
| `home_assistant` | TODO | Home Assistant REST API：`POST /api/services/<domain>/<service>`，再 `GET /api/states/<entity_id>` 確認 |
| `mqtt` | TODO | 需第三方套件（paho-mqtt）；publish `<prefix>/<id>/set`，等 `<prefix>/<id>/state` 回報 |

## 新增驅動的步驟

1. 在 `drivers.py` 繼承 `Driver`，實作 `apply` / `read`，並加入 `DRIVERS`。
2. 需要密鑰時用環境變數（在 `devices.json` 的 `drivers.<name>` 寫變數名），不要把密鑰寫進 repo。
3. 需要第三方套件時在技能內新增 `requirements.txt`，並在 `SKILL.md` 說明。
4. 在 `tests/` 加測試（以本機假伺服器或替身模擬，保持離線可跑）。
