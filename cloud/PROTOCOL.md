# 小賈維斯雲端版：網頁 ⇄ 伺服器通訊協定

伺服器：`python -m cloud.main --host 0.0.0.0 --port 8000`（aiohttp）。所有路徑都在同一個網域（RunPod 的 HTTPS 代理網址）。
每個登入帳號在伺服器上有一個 Session（沿用桌面版 JobsWindow 的流程，不顯示視窗）。

## 1. 網頁與 HTTP API

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/` | 已登入：回傳 `web/cloud.html`（雲端版主畫面）；未登入：302 到 `/login.html` |
| GET | `/login.html` 及 `web/` 底下其他靜態檔 | 公開（不含個人資料） |
| POST | `/api/register` | `{"username", "password"}` → 200 `{"ok": true, "user": "名稱"}`＋設定 Cookie；400 `{"error": "中文原因"}` |
| POST | `/api/login` | 同上；帳密錯誤 401 `{"error"}`；嘗試太多次 429 `{"error"}` |
| POST | `/api/logout` | 清除 Cookie，200 `{"ok": true}`；同帳號開著的分頁會收到 `bye` |
| GET | `/api/me` | 200 `{"user": "名稱"}`；未登入 401 |
| GET | `/api/panel` | 設定頁資料快照（第 4 節） |
| POST | `/api/panel` | `{"op": ..., ...}` 修改設定（第 4 節）→ `{"ok": true, "panel": 快照}` 或 `{"ok": false, "error": "原因", "panel": 快照}` |
| GET | `/api/chatlog` | 對話紀錄 `[{"id", "role": "user"/"ai", "name", "text"}]`（最近 200 則） |
| GET | `/api/reports` | `[{"file", "title", "time": "YYYY-MM-DD HH:MM", "size"}]`，新的在前 |
| GET | `/api/reports/<file>` | Markdown 原文（`text/markdown; charset=utf-8`）；加 `?download=1` 改成下載 |
| GET | `/healthz` | `{"llm": "就緒", "stt": "就緒", "tts": "就緒", "sessions": 3}`（公開，給部署檢查用） |
| GET | `/ws` | WebSocket（第 2、3 節），用 Cookie 驗證；未登入直接關閉（code 4401） |

- 帳號名稱：2～32 字，中英文、數字、底線、減號；不分大小寫不可重複。密碼至少 6 字。
- Cookie：`lc_session`，HttpOnly、SameSite=Lax、經 HTTPS 時加 Secure，30 天。
- 開放註冊（測試用）。

## 2. WebSocket：瀏覽器 → 伺服器

文字訊息都是 JSON，`t` 是種類。

| 訊息 | 說明 |
|---|---|
| `{"t": "hello", "audio": true}` | 連線後第一則。`audio`：這個分頁能不能收音與播放（之後會再送 `mic`） |
| `{"t": "action", "action": "tap", "target": "monitor"}` | 與桌面版 `/api/action` 相同：`tap`(target: home/standby/monitor/drive/docs/butler)、`settings`、`confirm`、`cancel`、`retry`、`dismiss`、`talk` |
| `{"t": "text", "text": "幫我查明天天氣"}` | 打字送出（對話紀錄頁），流程同語音指令 |
| `{"t": "mic", "on": true}` | 這個分頁開始（`true`）／停止（`false`）收音。開始收音的分頁成為「音訊分頁」：只有它的麥克風被採用、朗讀音訊只送給它 |
| `{"t": "played", "id": 12}` | 第 12 段音訊**實際開始播放**（字幕依此換句） |
| `{"t": "idle", "last": 12}` | 播放佇列已清空，最後播完的是第 12 段 |
| `{"t": "status", "online": true, "battery": 83, "charging": false}` | 使用者裝置的網路／電池狀態（不支援就 `battery: null`）；改變時送 |
| `{"t": "camera", "on": true}` | 相機已開啟／已關閉（回應伺服器的 `camera` 指令，或使用者自己在裝置頁切換） |
| `{"t": "clipboard", "text": "..."}` | 回應 `need_text`；使用者取消就送 `""` |
| `{"t": "music", "state": "playing"}` | 音樂播放器狀態：`playing`、`paused`、`ended`、`error`（加 `"code"`：YouTube 錯誤碼） |
| `{"t": "ping"}` | 保持連線（每 20 秒） |

二進位訊息：第一個位元組是種類。

| 種類 | 內容 |
|---|---|
| `0x01` 麥克風 | 之後是 Int16 小端序、單聲道、**16000 Hz** PCM。每段約 100 ms（1600 個樣本）。收音期間要持續送（包含靜音），伺服器用收到的樣本數計時 |
| `0x02` 相機畫面 | 之後是一張 JPEG（最長邊 ≤ 768 px，品質約 0.85） |

## 3. WebSocket：伺服器 → 瀏覽器

| 訊息 | 說明 |
|---|---|
| `{"t": "state", "state": {...}}` | 畫面狀態，與桌面版 SSE 的 `state` 完全相同：`page`、`overlay`、`brand`、`status`、`weather` |
| `{"t": "level", "v": 0.42}` | 聽指令時的音量 0～1（約每秒 15 次；網頁也可以改用自己算的麥克風音量） |
| `{"t": "owner", "audio": true}` | 這個分頁是不是音訊分頁。變成 `false` 時要停止收音、停止播放 |
| `{"t": "stop_audio"}` | 立刻停止並清空所有朗讀／提示音（使用者插話、停止朗讀）。之後不要為這些被清掉的段落送 `idle` |
| `{"t": "chat", "op": "add", "id": 7, "role": "user", "name": "小明", "text": "..."}` | 對話紀錄新增一則（`role`：`user`／`ai`；`name` 可能是空字串） |
| `{"t": "chat", "op": "update", "id": 8, "text": "..."}` | 更新一則（模型串流回覆時會連續更新同一則） |
| `{"t": "chat", "op": "clear"}` | 清空（新對話） |
| `{"t": "toast", "text": "...", "ms": 5000}` | 短暫提示（桌面版狀態列的訊息） |
| `{"t": "panel", "data": {...}}` | 設定頁資料有變（例如說「記住…」新增了記憶、錄聲紋的進度），內容同 `GET /api/panel` |
| `{"t": "open", "what": "settings"}` | 開啟設定頁（使用者說「打開設定」或點齒輪） |
| `{"t": "open", "what": "report", "url": "/api/reports/xxx.md", "title": "..."}` | 開啟報告檢視 |
| `{"t": "close", "what": "settings"}` | 關閉設定頁 |
| `{"t": "volume", "dir": "up"}` | 調整網頁的總音量（朗讀、提示音、音樂）：`up` ×1.25（最多 2）、`down` ×0.8（最少 0.1）、`mute`、`unmute`（回到靜音前） |
| `{"t": "need_text", "for": "minutes"}` | 需要會議內容：先試 `navigator.clipboard.readText()`，讀不到或太短就跳出貼上框（也可上傳 .txt），結果用 `clipboard` 回傳 |
| `{"t": "music", "op": "play", "title": "...", "candidates": ["videoId1", "videoId2"]}` | 用 YouTube 內嵌播放器播放第一個；出現錯誤 101／150（不允許嵌入）就換下一個，全部失敗送 `music` `error` |
| `{"t": "music", "op": "pause"}`／`"resume"`／`"stop"` | 控制音樂 |
| `{"t": "camera", "op": "start"}`／`"stop"`／`"snap"` | 開關相機；`snap`：立刻擷取一張送 `0x02` |
| `{"t": "enroll", ...}` | 錄聲紋進度（第 5 節） |
| `{"t": "bye", "reason": "logout"}` | 已登出（或帳號在別處登出），回登入頁 |

二進位訊息：

| 種類 | 內容 |
|---|---|
| `0x10` 音訊 | 位元組 1～4：段落編號 uint32 小端序；5～8：取樣率 uint32 小端序（通常 44100）；之後是 Int16 小端序、單聲道 PCM。依編號順序接續播放；開始播放某段時送 `played`，全部播完送 `idle` |

朗讀、喚醒提示音（叮咚）、鬧鐘鈴聲、喇叭測試音都用 `0x10` 送，網頁不用自己產生。

## 4. 設定頁資料（`GET /api/panel`、`POST /api/panel`）

快照：

```json
{
  "user": "帳號名稱",
  "settings": {"system_prompt": "...", "default_prompt": "...", "speak": true, "speed": 1.0,
               "wake": false, "wake_sensitivity": 4, "voice_threshold": 0.5, "city": "高雄",
               "standby_after": 60, "followup_seconds": 8, "sim_offline": false, "fullscreen": false},
  "sensitivity_names": {"1": "低", "2": "偏低", "3": "中", "4": "偏高", "5": "高"},
  "profiles": [{"slot": 0, "enabled": true, "name": "", "info": "", "wake_words": "小賈維斯",
                "voice": "已錄製（2026-11-30）", "has_voice": true, "summary": "第 1 位：小賈維斯", "error": ""}],
  "wake_hint": "給目前編輯中使用者的說明（多行文字）",
  "memory": [{"text": "我住台中", "time": "2026-11-30 10:00"}],
  "info": "模型、後端、語音辨識、朗讀、喚醒詞、技能的狀態（多行文字）",
  "voice_status": "等待喚醒",
  "camera": {"active": false},
  "mic": {"connected": true},
  "enroll": null,
  "reports": [{"file": "xxx.md", "title": "...", "time": "...", "size": 3202}]
}
```

`POST /api/panel` 的 `op`：

| op | 參數 | 說明 |
|---|---|---|
| `settings` | `values: {key: value}` | 上面 `settings` 的任一鍵；`system_prompt` 給空字串＝恢復預設 |
| `profile` | `slot`，以及 `name`、`info`、`wake_words`、`enabled` 任選 | 修改第 slot 位使用者；喚醒詞不合規則時 `ok: false` 並在 `error` 說明 |
| `profile_clear` | `slot` | 清除這位使用者（網頁先自己問「確定嗎」） |
| `voice_delete` | `slot` | 刪除聲紋（網頁先自己問） |
| `enroll_start` | `slot` | 開始錄聲紋（需要麥克風已開啟），進度看第 5 節 |
| `enroll_redo` | | 清掉已錄的次數，重新開始 |
| `enroll_save` | | 儲存（`ready` 且 `ok` 才可以） |
| `enroll_cancel` | | 取消 |
| `memory_add` | `text` | 新增記憶 |
| `memory_remove` | `index` | 刪除第 index 筆 |
| `new_chat` | | 開始新對話 |
| `camera` | `on` | 開／關相機（伺服器會送 `camera` 指令給音訊分頁） |
| `speaker_test` | | 播放測試音 |
| `report_delete` | `file` | 刪除一份報告 |

## 5. 錄聲紋（`{"t": "enroll", ...}`）

```json
{"t": "enroll", "state": "listening", "slot": 0, "word": "小賈維斯", "count": 1, "needed": 3,
 "message": "聽到了！請再說一次（還要 2 次）。", "can_save": false}
```

- `state`：`listening`（錄製中）、`ready`（已錄滿 `needed` 次）、`saved`、`cancelled`、`error`。
- `can_save`：錄滿而且幾次之間夠像（一致性 ≥ 0.45）才是 `true`；不夠像時 `message` 會請使用者重錄。
- 規則與桌面版相同：說 3 次喚醒詞；8 秒沒聽到會提示；只存聲紋特徵值，不存錄音。
- 錄製期間 `level` 訊息照常送，可以畫音量條。
