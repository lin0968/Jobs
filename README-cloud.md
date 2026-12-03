# 小賈維斯雲端版 — RunPod 部署說明

把小賈維斯放到雲端的 GPU 主機（RunPod）上執行，大家用瀏覽器打開網址就能用，電腦、手機都可以，不用在自己的裝置安裝任何東西。
一台主機可以讓多人同時使用（約 5～20 人），每個人註冊自己的帳號，設定、記憶、聲紋各自分開。

主機上執行的是：語言模型 Qwen3.5-4B（llama.cpp，CUDA）、語音辨識 whisper（whisper.cpp，CUDA）、朗讀 MeloTTS、喚醒詞與聲紋（sherpa-onnx）。
瀏覽器負責收音與播放，聲音透過 HTTPS 加密連線傳到主機。

你需要準備：

- 一個 RunPod 帳號（請自行到 runpod.io 註冊並儲值，需要信用卡）。
- 這台 Windows 電腦上的小賈維斯程式資料夾（用來打包要上傳的程式）。

## 費用（請先看）

- **依小時計費**：pod（租用的主機）開著就一直算錢，不管有沒有人在用。
  價格依 GPU 型號而不同，Community Cloud 通常比 Secure Cloud 便宜；建立 pod 時頁面會顯示每小時的價格，以那裡為準。
- **不測試時請「Stop」pod**：停止後不收 GPU 的錢，但磁碟空間（Volume）還是會按容量收儲存費（費率見 RunPod 的 Storage 頁面）。
- **測試結束請「Terminate」pod**：pod 和它的 Volume Disk 會一起刪除。如果另外建立了 Network Volume，還要到 Storage 頁面把它刪掉，才完全不再收費。
- 只在 RunPod 執行 `bash cloud/stop.sh` 不會省錢，那只是停掉小賈維斯，主機仍然在計費。

## 準備：在這台電腦打包程式

在程式資料夾（有 `config.py` 的那一層）開 PowerShell，執行：

```powershell
powershell -ExecutionPolicy Bypass -File cloud\pack.ps1
```

完成後會產生 `dist\localchat-cloud.tar.gz`（只有程式檔，不到幾 MB；模型會在主機上直接下載）。

## 第一次部署

### 1. 建立 RunPod 帳號

到 runpod.io 註冊、登入並儲值（這一步請自己完成）。

### 2. 選擇放資料的地方（二選一）

所有東西（程式、模型、帳號資料）都放在主機的 `/workspace`，需要 **40 GB 以上**。

- **A. Network Volume（要測好幾天時建議）**：左側 Storage → New Network Volume → 選一個有 RTX 4090 的資料中心 → 大小 40 GB 以上 → 建立。
  好處：pod 終止後資料還在，下次在同一個資料中心部署新的 pod、掛上這個 Volume，就不用再花 20～40 分鐘安裝。
- **B. pod 自帶的 Volume Disk（最簡單）**：建立 pod 時把 Volume Disk 設成 40 GB 以上。
  Stop 後資料還在，Terminate 就全部刪除。缺點：停止一段時間後，那台主機的 GPU 可能被別人租走，要等或重新部署。

### 3. 部署 pod

1. 左側 Pods → Deploy（用 Network Volume 的話，先在上方選擇那個 Volume）。
2. **GPU**：選 **RTX 4090**（24 GB 顯示記憶體）。沒有的話，RTX 3090、RTX A5000、L4、L40S、RTX 5090 這類 **24 GB 以上**的也可以。
   頁面上會顯示每種 GPU 搭配的 CPU 與記憶體，請選 **8 vCPU 以上、記憶體 32 GB 以上**。
3. **Template（範本）**：選 RunPod 官方的 **PyTorch** 範本（名稱類似「RunPod Pytorch 2.x」，要 Ubuntu 22.04 或 24.04、CUDA 12 以上）。
4. 按 **Edit Template**（或 Customize Deployment），設定：
   - Container Disk：**30 GB**
   - Volume Disk：**40 GB**（用 Network Volume 的話不用設）
   - Volume Mount Path：`/workspace`（預設值，不要改）
   - **Expose HTTP Ports：`8888,8000`**（8888 是 JupyterLab，8000 是小賈維斯，**一定要加 8000**）
5. 計費方式選 **On-Demand**（不要選 Spot／Interruptible，會被中途收回）。
6. 按 Deploy，等狀態變成 Running。

### 4. 打開 JupyterLab

在 pod 上按 **Connect** → **Jupyter Lab**（Port 8888），會開出一個網頁版的檔案管理與終端機。

### 5. 上傳程式

JupyterLab 左邊的檔案區就是 `/workspace`。按上方的上傳按鈕（向上箭頭），選 `dist\localchat-cloud.tar.gz`，等上傳完成。

### 6. 開終端機

選單 File → New → Terminal（或在 Launcher 頁面點 Terminal）。下面的指令都在這個終端機輸入（可以複製貼上）。

### 7. 解壓縮

```bash
mkdir -p /workspace/localchat
tar --no-same-permissions -xzf /workspace/localchat-cloud.tar.gz -C /workspace/localchat
cd /workspace/localchat
```

### 8. 安裝（只有第一次，約 20～40 分鐘）

```bash
bash cloud/setup.sh
```

會依序：安裝系統套件 → 安裝 Python 3.12 與套件 → 編譯語言模型與語音辨識引擎（最久）→ 下載模型（約 4.2 GB）。
最後出現「安裝完成」就好了。

- 中途失敗：看最後的錯誤訊息，修正後**再執行同一行**即可，已完成的步驟會自動略過。
- 安裝期間請不要關掉這個終端機分頁。不小心關掉的話，重新打開 JupyterLab，從左側「Running Terminals and Kernels」找回來，或直接再執行一次 `bash cloud/setup.sh`。

### 9. 啟動

```bash
bash cloud/start.sh
```

會顯示各部分的載入狀態，全部「就緒」後印出網址，例如：

```
   https://abc123xyz-8000.proxy.runpod.net
```

（也可以在 RunPod 的 pod 上按 Connect → HTTP Service [Port 8000] 打開同一個網址。）

### 10. 開始使用

1. 用 Chrome、Edge 或 Safari 打開上面的網址（手機也可以）。
2. 第一次使用先**註冊帳號**（帳號 2～32 個字，可以用中英文、數字、底線、減號；Email 必填、手機選填；密碼至少 6 個字；要勾選同意「隱私權與資料保密說明」），之後用帳號名稱或 Email 加密碼登入。
   也可以按「**免註冊體驗**」先試 3 次對話，或設定好 Google 登入後按「使用 Google 帳戶登入」（見下面「登入方式」）。
3. 點「**開始使用**」，瀏覽器詢問能不能使用麥克風時按「**允許**」。
4. 之後就可以用說的或打字跟小賈維斯對話；喚醒詞、聲紋、城市等可以在設定頁調整。

## 之後再使用（pod 停止過）

1. RunPod → Pods → 在 pod 上按 **Start**。
   （用 Network Volume 而 pod 已經 Terminate 的話：重新 Deploy 一個 pod 並選同一個 Volume，設定同第 3 步，記得 Expose 8000。）
2. Connect → Jupyter Lab → 開終端機，輸入：

```bash
cd /workspace/localchat
bash cloud/start.sh
```

- 伺服器**不會**隨 pod 開機自動啟動，每次開機都要執行一次 `start.sh`——除非照下面「開機自動啟動」設定過。
- pod 重新開機後第一次啟動，會自動補裝幾個系統程式庫（約 1 分鐘），這是正常的。

### 開機自動啟動（設定一次，之後按 Start 就好）

把 pod 的 **Container Start Command**（Edit Pod 裡的啟動指令；用 API 時是 `args`）設成：

```json
{"cmd": ["bash", "-c", "if [ -f /workspace/localchat/cloud/boot.sh ]; then cp /workspace/localchat/cloud/boot.sh /post_start.sh && chmod +x /post_start.sh; fi; exec /start.sh"]}
```

開機時它把 `cloud/boot.sh` 交給 RunPod 原本的開機程序（`/start.sh` 開好 SSH、JupyterLab 後會執行 `/post_start.sh`），
`boot.sh` 再在背景執行 `cloud/start.sh`，輸出寫在 `/workspace/start.out`。按 Start 後約 2～3 分鐘，
同一個網址（pod ID 不變）就能用了；`/workspace` 上還沒有程式時，pod 照原本的方式開機，不會開不了。
這台電腦的 `RunPodManager\tools\deploy_localchat.py persist <pod_id>` 會一次加好 `/workspace` 硬碟與這個啟動指令。
- 如果這次分到的 GPU 型號跟安裝時不同，`start.sh` 會請你先執行 `bash cloud/setup.sh`（自動重新編譯，約 20 分鐘）。
  想避免這件事，安裝時改用 `CUDA_ARCH='80;86;89' BUILD_DIR=/root/localchat-build bash cloud/setup.sh`：
  引擎一次編好 A100（8.0）、A40／A6000／3090（8.6）、L4／4090／L40S（8.9）三代，更新的卡（H100、5090 等）由驅動程式即時轉譯
  （第一次啟動會慢幾分鐘），換卡不用重新編譯。`BUILD_DIR` 把編譯暫存放在容器磁碟，在 Network Volume 上編譯比較慢。

### 用 Network Volume 時換 GPU（升級、降級或原本的卡被租走）

RunPod 內建的「Migrate」只能換到**同型號**的 GPU，而且 pod ID 和網址都會變。用 Network Volume 的話可以自己換：
在**同一個資料中心**部署新的 pod、掛上同一個 Volume（設定同第 3 步，啟動指令同上），不用重新安裝；
開機後 2～3 分鐘服務就起來，網址是新 pod 的網址。舊的 pod 確認不用後再 Terminate（Volume 不會被刪除）。
這台電腦的指令：`deploy_localchat.py create --gpu "<GPU 型號>" --dc <資料中心> --volume <Volume ID> --max-cost <每小時上限>`。

### 用自己的網域（Cloudflare Tunnel，例如 https://app.ssun.tw）

RunPod 的網址（`https://<pod ID>-8000.proxy.runpod.net`）換 pod 就會變；用 Cloudflare Tunnel 可以換成固定的網址，
pod 不用開任何連接埠（pod 主動連到 Cloudflare），HTTPS 憑證也由 Cloudflare 自動處理。

1. **網域交給 Cloudflare 管**：Cloudflare 網頁「新增網域」→ 選免費方案 → 檢查匯入的 DNS 紀錄（有公司信箱的話 MX 一定要在）→
   到買網域的地方（例如 GoDaddy）把名稱伺服器換成 Cloudflare 給的兩個。生效要幾分鐘到幾小時。
2. **建立 Tunnel**：Cloudflare 網頁「Tunnels → 建立 Tunnel」，取個名字；接著「新增路由 → 已發佈的應用程式」：
   子網域 `app`、網域選你的網域、服務 URL `http://localhost:8000`。DNS 紀錄會自動建立。
3. **把權杖放到 pod**：Tunnel 頁面的「Tunnel token」按 Copy，然後在這台電腦執行
   `RunPodManager\.venv\Scripts\python.exe RunPodManager\tools\set_tunnel_token.py <pod ID>`
   （權杖不會顯示；寫進 pod 的 `/workspace/localchat-data/cloudflared.token`，並啟動 Tunnel）。
   不用這個工具也可以：在 pod 上把權杖存成那個檔案（只放權杖一行），再執行 `bash cloud/tunnel.sh restart`。

之後 pod 每次開機，`boot.sh` 會自動啟動 Tunnel（`cloud/tunnel.sh`；cloudflared 放在 `/workspace/localchat-tools/bin`，
第一次會自動下載）。`stop.sh`／`start.sh` 重新啟動伺服器時不會動到 Tunnel，重啟那 1～3 分鐘網址會回 502。
換 pod：在新 pod 上照第 3 步再做一次，網址不變；舊 pod 要先 Stop，否則兩台會輪流接到流量。
查狀態：`bash cloud/tunnel.sh status`；紀錄：`/workspace/localchat-data/cloudflared.log`。
Google 登入要把新網址（例如 `https://app.ssun.tw`）加進 Google Cloud Console 用戶端 ID 的「已授權的 JavaScript 來源」。

## 更新程式

1. 在這台電腦重新打包（同「準備」那一節）。
2. 在 JupyterLab 上傳新的 `localchat-cloud.tar.gz`（問要不要覆蓋時選 Overwrite）。
3. 在終端機輸入：

```bash
cd /workspace/localchat
rm -rf app cloud web skills certs config.py README-cloud.md
tar --no-same-permissions -xzf /workspace/localchat-cloud.tar.gz -C /workspace/localchat
bash cloud/start.sh
```

先刪掉舊的程式檔，是為了不讓新版已經刪除的檔案留在主機上；Python 環境（`.venv`）、模型、帳號資料都不會受影響。
如果新版的 `cloud/requirements.txt` 有改（多了 Python 套件），在 `start.sh` 之前先執行一次 `bash cloud/setup.sh`（很快，已完成的步驟會略過）。

## 停止

- 只停小賈維斯：`bash cloud/stop.sh`（主機仍在計費）。
- 不用時：到 RunPod 網頁把 pod **Stop**；完全不用了：**Terminate**（並刪除 Network Volume）。

## 看紀錄

| 檔案（都在 `/workspace/localchat-data/`） | 內容 |
|---|---|
| `server.log` | 伺服器的輸出，出問題時最先看這個 |
| `server.log.1` | 上一次啟動的 `server.log` |
| `app.log` | 程式記下的錯誤（例如哪個引擎啟動失敗） |
| `llama-server.log` | 語言模型引擎的輸出 |
| `whisper-server-1.log`、`whisper-server-2.log`… | 語音辨識引擎的輸出 |
| `setup.log` | 安裝過程 |

常用指令：

```bash
tail -f /workspace/localchat-data/server.log     # 即時看伺服器輸出，按 Ctrl+C 離開（不會停止伺服器）
tail -n 100 /workspace/localchat-data/server.log # 看最後 100 行
ls -lt /workspace/localchat-data/*.log           # 列出所有紀錄檔
curl -s localhost:8000/healthz; echo             # 各部分狀態與目前連線數
nvidia-smi                                       # 顯示卡使用狀況
```

## 疑難排解

| 狀況 | 原因與處理 |
|---|---|
| 網頁打不開，或出現 502／Bad Gateway | 伺服器沒在執行或還在載入：在終端機執行 `bash cloud/start.sh`，等出現「已就緒」。確認 pod 的 Expose HTTP Ports 有 **8000**（沒有的話：pod 選單 → Edit Pod 加上 8000，pod 會重新開機，之後再執行 `start.sh`）。網址必須是 `https://（pod ID）-8000.proxy.runpod.net`。 |
| `start.sh` 一直顯示「載入中」，或出現「失敗」 | `start.sh` 會自動印出 `server.log` 最後 30 行，看裡面的錯誤。常見原因：模型沒下載完（再執行一次 `start.sh` 會續傳）、顯示記憶體不足（見下面）、引擎沒編譯（執行 `bash cloud/setup.sh`）。 |
| 瀏覽器不能使用麥克風 | 一定要用 **https** 網址（RunPod 的網址就是）。點網址列左邊的鎖頭或設定圖示 → 麥克風 → 允許，然後重新整理。手機請用 Chrome（Android）或 Safari（iPhone）；在 LINE、Facebook 等 App 裡直接開的網頁常常不能用麥克風。 |
| 沒有聲音 | 先在網頁上點一下（瀏覽器規定使用者操作過才能播放聲音）。檢查裝置音量與網頁音量（也可以用語音請它調大聲）。朗讀只會送到**正在收音的那個分頁**，同時開好幾個分頁時其他分頁不會出聲。可以用設定頁的喇叭測試確認。 |
| 放 YouTube 音樂時說「不允許嵌入」 | 有些影片的上傳者禁止在其他網站播放，系統會自動換下一個候選影片；全部都不行時請換一首歌或換歌手。 |
| 找不到 YouTube 音樂、搜尋被擋 | YouTube 常會擋雲端主機（資料中心）的連線。先執行 `bash cloud/setup.sh`（會把 yt-dlp 更新到最新版）再 `bash cloud/start.sh`；還是不行就過一段時間再試，或換一台 pod（不同的 IP）。 |
| AI 說「網路搜尋暫時無法使用」 | 搜尋用的 DuckDuckGo 對同一個 IP 有次數限制，雲端主機更容易被限制。通常幾分鐘後恢復；這段期間 AI 仍會回答，只是沒有最新資料。 |
| 回答很慢、顯示卡好像沒用上 | 執行 `nvidia-smi`，伺服器執行中應該看得到 llama-server、whisper-server 佔用顯示記憶體。沒有的話看 `server.log`；換過 GPU 型號請執行 `bash cloud/setup.sh`（自動重新編譯），也可以用 `FORCE_BUILD=1 bash cloud/setup.sh` 強制重新編譯。 |
| 顯示記憶體不足（out of memory、CUDA error） | 減少同時處理的對話數：`bash cloud/start.sh --parallel 4`（預設 8）；還不夠再加 `--whisper 1`；或改用小模型 `--model 0.8b`（會自動下載約 0.75 GB）。也可以換顯示記憶體更大的 GPU。 |
| pod 停止後按 Start 失敗（沒有可用的 GPU） | 那台主機的 GPU 被別人租走了，請稍後再試。用 Network Volume 的話，可以 Terminate 這個 pod，在同一個資料中心部署新的 pod 並掛上同一個 Volume。 |
| `setup.sh` 失敗 | 看畫面最後的錯誤與 `/workspace/localchat-data/setup.log`。網路問題再執行一次即可。「系統太舊」→ 改用 Ubuntu 22.04 以上的 PyTorch 範本；「找不到 nvcc」→ 改用 RunPod 官方 PyTorch 範本（內含 CUDA 開發工具）。 |
| 磁碟空間不夠 | Volume 至少要 40 GB。可以刪掉編譯暫存 `rm -rf /workspace/localchat-build`（約 2～3 GB；之後如需重新編譯會自動重新下載原始碼）。 |

## 登入方式：註冊、免註冊體驗、Google 登入

登入頁（`/login.html`）有三種方式，另外有「操作預覽」（`/preview.html`，不用登入就能看主要畫面）。

- **註冊**：帳號名稱、Email（必填，不分大小寫不能重複，可以用來登入）、手機號碼（選填；台灣手機 09 開頭 10 碼，其他國家加國碼，統一存成 +886… 格式）、密碼兩次。
  要勾選同意「隱私權與資料保密說明」（登入頁裡的完整說明）。系統不寄驗證信，所以 Email 沒有驗證過。
- **免註冊體驗**：按一下就建立暫時的訪客帳號，可以對話 **3 次**（語音或打字都算一次；回答「好／取消」這類確認不算），
  用完後小賈維斯會請他註冊。體驗中按「註冊」會把訪客帳號直接轉成正式帳號，設定與對話都保留。
  訪客帳號 **24 小時後**（或登出後）連同資料夾自動刪除；同一個 IP 每小時最多建立 3 個，全站每小時最多 30 個。
- **Google 登入**：用 Google 帳號登入，免去想帳號密碼。第一次登入會自動建立帳號（名稱取自 Google 名稱，重複時加數字）；
  如果同一個 Email 已經用密碼註冊過，要先輸入一次那個帳號的密碼才會連結（避免別人先用你的 Email 註冊來搶帳號），之後兩種方式都能登入。

### 開啟 Google 登入（要自己到 Google Cloud Console 建立「用戶端 ID」）

沒有設定的話，登入頁不會顯示 Google 按鈕，其他功能照常。

1. 打開 [Google Cloud Console](https://console.cloud.google.com/)，選擇或建立一個專案。
2. 左側選單 → **API 和服務** → **OAuth 同意畫面**（新版叫 Google Auth Platform → 品牌）：
   使用者類型選「**外部**」，填應用程式名稱（例如「小賈維斯」）、使用者支援 Email、開發人員聯絡 Email，其餘可以先空著。
   只用到 `openid`、`email`、`profile` 這些基本範圍，不需要 Google 審查。
   狀態是「測試中」時只有「測試使用者」名單裡的帳號能登入；要讓所有人都能用，按「**發布應用程式**」改成「正式版」。
3. **API 和服務** → **憑證** → **建立憑證** → **OAuth 用戶端 ID**：
   - 應用程式類型：**網頁應用程式**
   - **已授權的 JavaScript 來源**：填網站的網址（只要 `https://網域`，結尾不要加 `/`），例如
     `https://abc123xyz-8000.proxy.runpod.net`；在自己電腦測試時再加 `http://localhost:8000`（連接埠要和實際使用的一樣）。
     注意 Google 不接受 `http://127.0.0.1`，測試時請用 `localhost` 打開網頁。換了 pod（網址變了）要回來加上新網址。
   - 「已授權的重新導向 URI」不用填。
4. 建立後複製「**用戶端 ID**」（長得像 `1234567890-xxxx.apps.googleusercontent.com`）。
   用戶端 ID 本來就是公開的（會出現在網頁上）；「用戶端密鑰」用不到，不要放到主機上。
5. 把用戶端 ID 交給伺服器（二選一），然後重新啟動 `bash cloud/start.sh`：
   - **建議**：在主機上建立 `/workspace/localchat-data/cloud.env`，內容一行：

     ```bash
     LOCALCHAT_GOOGLE_CLIENT_ID=1234567890-xxxx.apps.googleusercontent.com
     ```

     `start.sh`（包括開機自動啟動）每次都會讀這個檔，重開機也不用再設定。
   - 或是啟動時直接帶入（只有這一次有效）：`LOCALCHAT_GOOGLE_CLIENT_ID=… bash cloud/start.sh`。
     在自己電腦跑 `python -m cloud.main` 時，同樣先設定環境變數 `LOCALCHAT_GOOGLE_CLIENT_ID`。
6. 打開登入頁，應該會看到「使用 Google 帳戶登入」按鈕。伺服器會向 Google（`oauth2.googleapis.com/tokeninfo`）確認登入資料，
   檢查用戶端 ID、發行者、有效期限與 Email 是否已驗證，所以主機要能連到 Google。

`cloud.env` 也可以放其他設定：`LOCALCHAT_GUEST=0` 關閉免註冊體驗；`LOCALCHAT_PHONE_REQUIRED=1` 讓手機號碼變成必填。

## 限制

- **開放註冊**：任何知道網址的人都可以註冊或免註冊體驗（測試用設計）。請不要把網址公開，測試完就停止 pod。
- **鬧鐘、計時器只有在網頁開著時才會響**：鈴聲是從伺服器送到開著的網頁播放；網頁關掉，或手機螢幕關閉讓瀏覽器休眠時，就聽不到。
- **所有使用者共用伺服器的時區 Asia/Taipei（台灣時間）**：「明天早上七點」一律以台灣時間計算。
- 伺服器不會隨 pod 開機自動啟動，每次都要執行 `bash cloud/start.sh`。
- 同時使用的人越多，回答越慢；大約 5～20 人。

## 隱私

給使用者看的完整說明在登入頁的「隱私權與資料保密說明」（`web/login.html`），內容依照目前的程式撰寫；
之後改了程式（例如對話紀錄改成存檔、加了新的外部服務），記得一起更新那份說明。

- 說話的聲音會傳到伺服器做辨識，**不會存成錄音檔**。
- **聲紋只存成一串數字**（特徵值），放在該帳號的資料夾，無法還原成聲音。
- 設定、記憶、使用者資料、鬧鐘、報告存在伺服器上該帳號的資料夾（`/workspace/localchat-data/accounts/帳號編號`）；
  帳號名稱、Email、手機與密碼雜湊（scrypt）在 `/workspace/localchat-data/accounts.db`。
- **對話紀錄只在伺服器記憶體裡**（最多 200 則），不寫進硬碟；閒置 30 分鐘或重新啟動伺服器就消失。
- 網路搜尋的關鍵字會送到 DuckDuckGo；天氣查詢送經緯度或地名到 Open-Meteo；查附近店家送位置或地名到 OpenStreetMap 的 Nominatim／Overpass；
  放音樂、影片時的歌名或關鍵字會送到 YouTube／Bilibili／優酷，影片模式由使用者的瀏覽器直接連平台的播放器。
- 位置只在使用者問「附近」時向瀏覽器要一次，伺服器只放在記憶體（10 分鐘內重複使用），不存檔。
- 主機到 RunPod 代理之間是 HTTP，瀏覽器到 RunPod 代理之間是 HTTPS。
- 免註冊體驗的帳號 24 小時後自動刪除；正式帳號目前沒有「自己刪除帳號」的功能，使用者要求時請手動刪除：
  停止伺服器（`bash cloud/stop.sh`）後，在 `/workspace/localchat` 執行（把 `7` 換成帳號編號，編號可以從 `accounts/` 資料夾名稱或資料庫查到）：

  ```bash
  .venv/bin/python -c "import sqlite3,shutil; i=7; db=sqlite3.connect('/workspace/localchat-data/accounts.db'); db.execute('DELETE FROM sessions WHERE user_id=?',(i,)); db.execute('DELETE FROM users WHERE id=?',(i,)); db.commit(); shutil.rmtree(f'/workspace/localchat-data/accounts/{i}', ignore_errors=True)"
  ```
- RunPod 是第三方的主機服務，請不要在測試時說出或輸入敏感資料。
- **刪除所有帳號與資料**：

  ```bash
  bash cloud/stop.sh
  rm -rf /workspace/localchat-data
  ```

  連同程式、模型全部刪除：`rm -rf /workspace/localchat*`；或直接在 RunPod Terminate pod（並刪除 Network Volume）。

## 附錄

### 主機上的資料夾

| 資料夾 | 內容 |
|---|---|
| `/workspace/localchat` | 程式（含 Python 環境 `.venv`） |
| `/workspace/localchat-models` | 模型（約 4.2 GB） |
| `/workspace/localchat-data` | 帳號資料庫、各帳號資料、紀錄檔 |
| `/workspace/localchat-engine` | 編譯好的 llama-server、whisper-server |
| `/workspace/localchat-build` | 編譯暫存（可以刪） |
| `/workspace/localchat-tools` | uv、Python 3.12、cmake |

路徑可以在 `cloud/common.sh` 最上面修改。

### `start.sh` 的參數

`bash cloud/start.sh` 後面的參數會原封不動交給伺服器（`python -m cloud.main`）：

| 參數 | 說明 |
|---|---|
| `--parallel N` | 語言模型同時處理幾段對話（預設 8；顯示記憶體不足時調低） |
| `--whisper N` | 語音辨識程序數（預設 2） |
| `--tts N` | 朗讀合成器數（預設 3） |
| `--model 4b`／`--model 0.8b` | 語言模型（0.8b 較小較快，但比較笨；缺少的模型會自動下載） |
| `--backend auto`／`cuda`／`cpu` | 推論後端（預設 auto） |
| `--port N` | 連接埠（預設 8000；改了的話 RunPod 也要開放同一個 HTTP 連接埠） |

環境變數 `START_TIMEOUT=900`：最多等幾秒讓模型載入完成。

### `setup.sh` 的選項

寫在指令前面，例如 `FORCE_BUILD=1 bash cloud/setup.sh`：

| 選項 | 說明 |
|---|---|
| `FORCE_BUILD=1` | 即使已經編譯過也重新編譯引擎 |
| `SKIP_MODELS=1` | 不下載模型（`start.sh` 啟動前會自動補下載） |
| `LLM_MODEL=0.8b` | 下載 0.8B 語言模型 |
| `CUDA_ARCH=89` | 指定顯示卡架構（預設 native＝這台的顯示卡） |
| `BUILD_CPU=1` | 另外編譯 CPU 版語言模型引擎（沒有顯示卡時的後備） |
| `BUILD_JOBS=8` | 同時編譯幾個檔案（預設自動決定） |

使用的版本：llama.cpp b12651、whisper.cpp v1.9.6、Python 3.12、PySide6 6.12.0、sherpa-onnx 2.0.3。
