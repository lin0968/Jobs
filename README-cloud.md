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
2. 第一次使用先**註冊帳號**（帳號 2～32 個字，可以用中英文、數字、底線、減號；密碼至少 6 個字），之後用同一組帳密登入。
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

- 伺服器**不會**隨 pod 開機自動啟動，每次開機都要執行一次 `start.sh`。
- pod 重新開機後第一次啟動，會自動補裝幾個系統程式庫（約 1 分鐘），這是正常的。
- 如果這次分到的 GPU 型號跟安裝時不同，`start.sh` 會請你先執行 `bash cloud/setup.sh`（自動重新編譯，約 20 分鐘）。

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

## 限制

- **開放註冊**：任何知道網址的人都可以註冊並使用（測試用設計）。請不要把網址公開，測試完就停止 pod。
- **鬧鐘、計時器只有在網頁開著時才會響**：鈴聲是從伺服器送到開著的網頁播放；網頁關掉，或手機螢幕關閉讓瀏覽器休眠時，就聽不到。
- **所有使用者共用伺服器的時區 Asia/Taipei（台灣時間）**：「明天早上七點」一律以台灣時間計算。
- 伺服器不會隨 pod 開機自動啟動，每次都要執行 `bash cloud/start.sh`。
- 同時使用的人越多，回答越慢；大約 5～20 人。

## 隱私

- 說話的聲音會傳到伺服器做辨識，**不會存成錄音檔**。
- **聲紋只存成一串數字**（特徵值），放在該帳號的資料夾，無法還原成聲音。
- 設定、記憶、對話紀錄、報告存在伺服器上該帳號的資料夾（`/workspace/localchat-data`）。
- 網路搜尋的關鍵字會送到 DuckDuckGo；放音樂時的歌名會送到 YouTube。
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
