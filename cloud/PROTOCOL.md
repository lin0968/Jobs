# 小賈維斯雲端版：網頁 ⇄ 伺服器通訊協定

伺服器：`python -m cloud.main --host 0.0.0.0 --port 8000`（aiohttp）。所有路徑都在同一個網域（RunPod 的 HTTPS 代理網址）。
每個登入帳號在伺服器上有一個 Session（沿用桌面版 JobsWindow 的流程，不顯示視窗）。

## 1. 網頁與 HTTP API

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/` | 已登入：回傳 `web/cloud.html`（雲端版主畫面）；未登入：302 到 `/login.html` |
| GET | `/login.html` 及 `web/` 底下其他靜態檔 | 公開（不含個人資料） |
| POST | `/api/register` | `{"username", "password", "email", "phone", "agree": true}` → 200 `{"ok": true, "user": "名稱"}`＋設定 Cookie；400 `{"error": "中文原因"}`；同一個 IP 註冊太多 429。目前是訪客（免註冊體驗）的話直接轉成正式帳號（帳號編號、資料、對話都保留） |
| POST | `/api/login` | `{"username": "帳號名稱或 Email", "password"}`，回應同上；帳密錯誤 401 `{"error"}`；嘗試太多次 429 `{"error"}` |
| POST | `/api/logout` | 清除 Cookie，200 `{"ok": true}`；同帳號開著的分頁會收到 `bye`。訪客登出後帳號在一分鐘內刪除 |
| GET | `/api/me` | 200 `{"user": "名稱", "guest": false, "email": "...", "google": false}`；訪客：`{"user", "guest": true, "remaining": 2, "turns": 3, "expires": Unix 秒}`；未登入 401 |
| GET | `/api/config` | 公開：`{"google_client_id": "…或空字串", "guest": true, "guest_turns": 3, "guest_hours": 24, "phone_required": false}`（登入頁用） |
| POST | `/api/guest` | 免註冊體驗：建立訪客帳號並登入（Cookie 24 小時）→ `{"ok": true, "user": "訪客-xxxxxx", "guest": true}`；已經登入就沿用原帳號；關閉時 403；同一個 IP 每小時 3 個、全站每小時 30 個，超過 429 |
| POST | `/api/google` | `{"credential": "Google ID token", "password"?}` → 伺服器向 `oauth2.googleapis.com/tokeninfo` 確認（aud＝設定的用戶端 ID、iss、exp、email_verified），200 `{"ok": true, "user", "created": true/false}`；驗證失敗 401；沒設定 Google 登入 404；Email 已經用密碼註冊過 409 `{"error", "link": true, "user": "名稱"}`（帶那個帳號的 `password` 再送一次就連結）；連不到 Google 502 |
| GET | `/api/panel` | 設定頁資料快照（第 4 節） |
| POST | `/api/panel` | `{"op": ..., ...}` 修改設定（第 4 節）→ `{"ok": true, "panel": 快照}` 或 `{"ok": false, "error": "原因", "panel": 快照}` |
| GET | `/api/chatlog` | 對話紀錄 `[{"id", "role": "user"/"ai", "name", "text"}]`（最近 200 則） |
| GET | `/api/reports` | `[{"file", "title", "time": "YYYY-MM-DD HH:MM", "size"}]`，新的在前 |
| GET | `/api/reports/<file>` | Markdown 原文（`text/markdown; charset=utf-8`）；加 `?download=1` 改成下載 |
| GET | `/api/media/<代碼>` | 音樂／影片的音訊轉送（第 6 節）：支援 `Range`（回 206＋`Content-Range`），`Content-Type` 是 `audio/mp4` 等；只有登記這個代碼的帳號能用，6 小時後失效（404）；解析不到音訊 502 |
| GET | `/manifest.webmanifest`、`/icons/*.png` | PWA 設定與圖示（可以「加到主畫面」） |
| GET | `/healthz` | `{"llm": "就緒", "stt": "就緒", "tts": "就緒", "sessions": 3}`（公開，給部署檢查用） |
| GET | `/ws` | WebSocket（第 2、3 節），用 Cookie 驗證；未登入直接關閉（code 4401） |

- 帳號名稱：2～32 字，中英文、數字、底線、減號，不能用「訪客」開頭；不分大小寫不可重複。密碼 6～128 字。
- Email 必填、不分大小寫不可重複（存成小寫）；手機選填（`LOCALCHAT_PHONE_REQUIRED=1` 改成必填），台灣 09xxxxxxxx 或 +國碼，存成 `+886912345678` 格式。
- Cookie：`lc_session`，HttpOnly、SameSite=Lax、經 HTTPS 時加 Secure，30 天（訪客 24 小時）。
- 開放註冊（測試用）。免註冊體驗（`LOCALCHAT_GUEST=0` 關閉）：訪客可以處理 3 句話（語音或打字；回答確認畫面的好／取消／重試不算），之後回覆「免費體驗已經用完了，註冊帳號就能繼續使用。」；24 小時後連同資料夾刪除。
- Google 登入：環境變數 `LOCALCHAT_GOOGLE_CLIENT_ID`（見 README-cloud.md）；沒設定時 `/api/config` 的 `google_client_id` 是空字串，登入頁不顯示按鈕。

## 2. WebSocket：瀏覽器 → 伺服器

文字訊息都是 JSON，`t` 是種類。

| 訊息 | 說明 |
|---|---|
| `{"t": "hello", "audio": true, "tz": "Asia/Taipei", "lang": "zh-TW", "mobile": false, "ios": false, "audio_first": false}` | 連線後第一則。`audio`：這個分頁能不能收音與播放（之後會再送 `mic`）。`tz`（`Intl` 時區）、`lang`：決定影音平台（中國大陸＝`Asia/Shanghai`、`Asia/Urumqi`、`Asia/Chongqing`、`Asia/Harbin`、`Asia/Kashgar`，台港澳不算）；`mobile`、`ios`：手機／平板；`audio_first`：手機、平板、Safari（自動播放方式用「只有聲音」） |
| `{"t": "action", "action": "tap", "target": "monitor"}` | 與桌面版 `/api/action` 相同：`tap`(target: home/standby/monitor/drive/docs/butler)、`settings`、`confirm`、`cancel`、`retry`、`dismiss`、`talk` |
| `{"t": "text", "text": "幫我查明天天氣"}` | 打字送出（對話紀錄頁），流程同語音指令 |
| `{"t": "mic", "on": true}` | 這個分頁開始（`true`）／停止（`false`）收音。開始收音的分頁成為「音訊分頁」：只有它的麥克風被採用、朗讀音訊只送給它 |
| `{"t": "played", "id": 12}` | 第 12 段音訊**實際開始播放**（字幕依此換句） |
| `{"t": "idle", "last": 12}` | 播放佇列已清空，最後播完的是第 12 段 |
| `{"t": "status", "online": true, "battery": 83, "charging": false}` | 使用者裝置的網路／電池狀態（不支援就 `battery: null`）；改變時送 |
| `{"t": "camera", "on": true}` | 相機已開啟／已關閉（回應伺服器的 `camera` 指令，或使用者自己在裝置頁切換） |
| `{"t": "clipboard", "text": "..."}` | 回應 `need_text`；使用者取消就送 `""` |
| `{"t": "music", "state": "playing", "title": "...", "platform": "youtube"}` | 音樂播放器狀態：`playing`、`paused`（使用者在網頁或鎖定畫面按暫停也會送）、`ended`（播完或按停止）、`closed`（按 × 關閉，伺服器當成停止）、`error`（加 `"code"`：YouTube 錯誤碼，`-1`＝載入不了 YouTube；這個平台的候選全部不能播，伺服器會改用下一個平台）。重新連線時網頁會再送一次目前狀態，之後的控制就送到這個連線 |
| `{"t": "location", "lat": 22.627, "lon": 120.301, "acc": 35}` | 回應 `need_location`：使用者的位置（`acc` 誤差公尺，可為 `null`）。只在伺服器要的時候取一次，不在背景追蹤 |
| `{"t": "location", "status": "asking"}` | 瀏覽器正在問使用者要不要允許取得位置：伺服器改成最多等 25 秒，畫面提示按「允許」 |
| `{"t": "location", "error": "denied"}` | 取不到位置：`denied`（不允許）、`insecure`（不是 HTTPS）、`unsupported`、`unavailable`、`timeout` |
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
| `{"t": "volume", "dir": "up"}`／`{"t": "volume", "dir": "set", "level": 50}` | 調整網頁的總音量（朗讀、提示音、音樂、影片），刻度 0～100%（預設 80%）：`up`／`down` 對齊到下一個 10%、`set`（`level` 0～100，「調到最大」＝100、「最小」＝10）、`mute`、`unmute`。有音訊分頁就只送給它，沒有（只打字）就送給所有分頁。朗讀增益＝(音量/80%)²，後面有限幅器不會破音；YouTube `setVolume(音量)`；`<audio>` 音量＝音量^1.5。iPhone／iPad 不能用程式調媒體音量（只有靜音有效），網頁會提示用側邊按鍵 |
| `{"t": "need_text", "for": "minutes"}` | 需要會議內容：先試 `navigator.clipboard.readText()`，讀不到或太短就跳出貼上框（也可上傳 .txt），結果用 `clipboard` 回傳 |
| `{"t": "need_location"}` | 需要使用者的位置（「附近有什麼好吃的」）：`navigator.geolocation.getCurrentPosition`（只有 HTTPS／localhost 能用），結果用 `location` 回傳。有收音分頁時只送給它，沒有就送給所有分頁（用第一個回覆）。伺服器等 8 秒（收到 `asking` 後 25 秒），逾時或失敗就改用設定的城市找；位置只放在記憶體、10 分鐘內重複使用，不存檔 |
| `{"t": "music", "op": "play", "title", "platform", "platform_name", "mode", "note", "items": [...], "candidates": [...]}` | 播放音樂／影片，見第 6 節。送給音訊分頁；沒有音訊分頁就送給最後打字的分頁 |
| `{"t": "music", "op": "pause"}`／`"resume"`／`"stop"` | 控制音樂（送給實際在播的那個分頁） |
| `{"t": "camera", "op": "start"}`／`"stop"`／`"snap"` | 開關相機；`snap`：立刻擷取一張送 `0x02` |
| `{"t": "enroll", ...}` | 錄聲紋進度（第 5 節） |
| `{"t": "guest", "guest": true, "remaining": 2, "exhausted": false}` | 訪客每說一句（被計次時）送一次：還剩幾次；`exhausted: true`＝這句因為次數用完被拒絕（網頁請他註冊）。`guest: false`＝已經轉成正式帳號 |
| `{"t": "bye", "reason": "logout"}` | 已登出（或帳號在別處登出），回登入頁；`reason: "expired"`＝訪客帳號過期被刪除 |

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
               "standby_after": 60, "conversation_seconds": 60, "sim_offline": false, "fullscreen": false,
               "video_platform": "auto", "play_mode": "auto"},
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

`conversation_seconds`：喚醒後免喚醒時間（10～300 秒，預設 60）。
- 平常只偵測喚醒詞，不辨識其他聲音（`voice_status` 是「等待喚醒」）；說喚醒詞或點畫面上的球才開始一次對話（`overlay.kind` = `listening`）。
- 叫醒後、以及每次回答完（`followup`，計時從說完那一刻重新開始），這麼多秒內不用再叫名字就能接著說。
- 回答完後的這段時間裡聽到雜音（聽不出內容、只有「嗯、啊」）不回話、也不延長；時間到還沒說出指令就結束這次對話（`overlay` 回到 `null`），之後要再說喚醒詞。
- 剛叫醒或點球後聽不清楚，才會回「抱歉，我沒聽清楚，可以再說一次嗎？」。確認／失敗畫面固定等 15 秒；音樂播放中、或不需要接著說的回覆（例如調音量、換頁）說完就結束對話。
- 舊鍵 `followup_seconds` 仍可在 `POST settings` 送（當成 `conversation_seconds`），快照裡不再出現。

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

## 6. 音樂與影片（`music`）

伺服器在使用者選的平台搜尋（`cloud/media.py`），網頁播放（`web/cloud-media.js`）。

```json
{"t": "music", "op": "play", "title": "周杰倫 Jay Chou【晴天 Sunny Day】", "platform": "youtube", "platform_name": "YouTube",
 "mode": "video", "note": "",
 "items": [{"id": "DYptgVvkVLQ", "title": "...", "duration": 319, "thumb": "https://i.ytimg.com/vi/DYptgVvkVLQ/hqdefault.jpg",
            "embed": "https://www.youtube.com/embed/DYptgVvkVLQ", "page": "https://www.youtube.com/watch?v=DYptgVvkVLQ",
            "audio": "/api/media/3q2-7wW…"}],
 "candidates": ["DYptgVvkVLQ", "..."]}
```

- `platform`：`youtube`、`bilibili`、`youku`。設定 `video_platform`：`auto`（瀏覽器時區在中國大陸先用優酷，其他地方先用 YouTube）或指定平台。
  搜尋失敗、找不到，或網頁回報 `error`（候選全部不能嵌入、載入不了 YouTube）時，伺服器依序改用下一個平台
  （其他地方：YouTube → Bilibili → 優酷；中國大陸：優酷 → Bilibili → YouTube），並用 `note`／`toast` 告訴使用者。
- `items`：候選（最多 5 個，像單曲的排前面）。`embed`：內嵌網址（YouTube 由 IFrame API 載入；Bilibili
  `player.bilibili.com/player.html?bvid=…&autoplay=1`；優酷 `player.youku.com/embed/<id>`）。`audio`：音訊轉送網址，
  YouTube、Bilibili 才有（優酷擋下載工具，是 `null`）。`candidates`：同 `items` 的 `id`（舊版網頁用）。
- `mode`：`video`（影片卡片）或 `audio`（只有聲音：`<audio>` 播 `audio`，切換 App、鎖定螢幕也會繼續播，有鎖定畫面控制）。
  設定 `play_mode`：`auto`（`hello` 的 `audio_first`＝手機、平板、Safari 用 `audio`，其他用 `video`）、`video`、`audio`。
  `mode` 是 `audio` 時伺服器先在背景解析第一個的音訊。
  YouTube 擋這台伺服器的 IP（機房常見，要求「證明不是機器人」）而 `mode` 是 `audio` 時：伺服器先試解析，拿不到就自動在
  Bilibili 搜同一首、確定拿得到音訊後改送 Bilibili（`note`：「YouTube 不能只播聲音，改用 Bilibili（可以背景播放）」），
  之後 30 分鐘直接用 Bilibili，不再試 YouTube；Bilibili 也不行才照送 YouTube（網頁改用影片）。`video` 不受影響。
- 網頁的處理：
  - 第一次點擊／按鍵時用無聲音訊解鎖 `<audio>`、恢復 AudioContext，之後伺服器叫播放都能自動出聲。
  - 影片被瀏覽器擋自動出聲（YouTube `onAutoplayBlocked`，或 4.5 秒內沒開始播）：有 `audio` 就改用只有聲音；
    沒有就先靜音播放，卡片上顯示「點一下開啟聲音」；還不行就請使用者直接點影片的播放鍵。
  - `audio` 載入失敗（伺服器 502，例如機房 IP 被 YouTube 擋）：改用內嵌影片。
  - YouTube 錯誤 101／150／100：換下一個候選；全部失敗送 `{"t": "music", "state": "error", "code": 150}`。
  - Bilibili／優酷的內嵌網頁沒有控制介面：暫停＝卸載並記住時間（Bilibili 繼續時從同一秒開始，優酷從頭）；有片長就時間到當成播完。
  - 手機切到背景時影片會被瀏覽器停掉：有 `audio` 就改用 `<audio>` 從同一秒接著播。播放影片或收音時要求螢幕不要關（Wake Lock）。
  - 卡片：× 關閉（送 `closed`）、暫停／繼續、停止、音量 －／滑桿／＋、「看影片」／「只聽聲音」切換。
- 音樂在播或暫停中時，「關閉影片」「停止播放」「暫停一下」「繼續播放」「停」這類固定說法不經模型直接處理（`CloudMusic.quick`）。
