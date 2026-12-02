#!/usr/bin/env bash
# 小賈維斯雲端版：啟動伺服器（每次 pod 開機後執行一次；已經在執行時會先停掉再重新啟動）。
#
#   cd /workspace/localchat && bash cloud/start.sh
#   bash cloud/start.sh --parallel 4 --whisper 1     其他參數會原封不動交給 python -m cloud.main
#
# cloud.main 的參數：--parallel N（同時處理幾段對話，預設 8）、--whisper N（語音辨識程序數，預設 2）、
#   --tts N（朗讀合成器數，預設 3）、--backend auto|cuda|cpu、--model 4b|0.8b、--port N（預設 8000）
# 環境變數：START_TIMEOUT=900（最多等幾秒讓模型載入完成）
# 伺服器的輸出寫在 /workspace/localchat-data/server.log；停止用 bash cloud/stop.sh。
set -Eeuo pipefail

# shellcheck source=cloud/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
lc_export_env

START_TIMEOUT="${START_TIMEOUT:-900}"

# 從參數找出連接埠與模型（其餘照樣傳下去）
PORT="$LOCALCHAT_PORT"
MODEL_ARG=""
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
    case "${args[i]}" in
        --port) PORT="${args[i + 1]:-$PORT}" ;;
        --port=*) PORT="${args[i]#--port=}" ;;
        --model) MODEL_ARG="${args[i + 1]:-}" ;;
        --model=*) MODEL_ARG="${args[i]#--model=}" ;;
    esac
done

lc_info "== 啟動小賈維斯雲端版  $(date '+%Y-%m-%d %H:%M:%S %Z') =="

# ── 1. 檢查安裝 ──────────────────────────────────────────────────────────────
[ -x "$PY" ] || lc_die "找不到 Python 環境（$VENV）。請先執行：bash cloud/setup.sh"
[ -f "$CODE_DIR/cloud/main.py" ] || lc_die "找不到 $CODE_DIR/cloud/main.py，程式檔不完整，請重新上傳並解壓縮。"
[ -x "$ENGINE_DIR/llama-cuda/llama-server" ] || [ -x "$ENGINE_DIR/llama-cpu/llama-server" ] \
    || lc_die "找不到 llama-server（$ENGINE_DIR）。請先執行：bash cloud/setup.sh"
[ -x "$ENGINE_DIR/whisper/whisper-server" ] || lc_die "找不到 whisper-server（$ENGINE_DIR）。請先執行：bash cloud/setup.sh"
lc_fix_perms

# ── 2. 系統程式庫（pod 重新開機後容器磁碟被重置，需要補裝）──────────────────
lc_ensure_runtime || lc_die "系統程式庫不齊全，無法啟動（見上面的訊息）。"

# ── 3. 顯示卡 ────────────────────────────────────────────────────────────────
if [ -z "$(lc_gpu_caps)" ]; then
    lc_warn "看不到顯示卡（nvidia-smi 失敗）。語言模型會改用 CPU，非常慢。"
else
    lc_info "顯示卡：$(lc_gpu_names | paste -sd';' -)"
    if [ -x "$ENGINE_DIR/llama-cuda/llama-server" ] && lc_gpu_changed "$ENGINE_DIR/llama-cuda/BUILD_INFO"; then
        lc_die "顯示卡型號和編譯時不同（編譯時運算能力 $(lc_stamp_get "$ENGINE_DIR/llama-cuda/BUILD_INFO" gpu_cc)，現在 $(lc_gpu_caps)）。請先執行 bash cloud/setup.sh（會自動重新編譯，約 20 分鐘）。"
    fi
    if [ -x "$ENGINE_DIR/whisper/whisper-server" ] && lc_gpu_changed "$ENGINE_DIR/whisper/BUILD_INFO"; then
        lc_die "顯示卡型號和編譯時不同。請先執行 bash cloud/setup.sh（會自動重新編譯）。"
    fi
fi

# ── 4. 模型（缺少的會自動下載）──────────────────────────────────────────────
"$PY" "$CODE_DIR/cloud/fetch_models.py" ${MODEL_ARG:+--model "$MODEL_ARG"} \
    || lc_die "模型下載失敗。網路恢復後再執行一次 bash cloud/start.sh，會從中斷處繼續。"

# ── 5. 停掉上次留下的程序 ────────────────────────────────────────────────────
lc_info "停止上次的伺服器…"
lc_stop_all
for ((i = 0; i < 20; i++)); do
    lc_port_busy "$PORT" || break
    sleep 0.5
done
if lc_port_busy "$PORT"; then
    lc_die "連接埠 $PORT 被其他程式占用。可以用 --port 換一個（RunPod 也要開放同一個 HTTP 連接埠）。"
fi

# ── 6. 啟動 ──────────────────────────────────────────────────────────────────
mkdir -p "$DATA_DIR"
[ -f "$SERVER_LOG" ] && mv -f "$SERVER_LOG" "$SERVER_LOG.1"
rm -f "$PID_FILE"
cd "$CODE_DIR"
lc_info "啟動伺服器（輸出寫在 $SERVER_LOG）…"
# setsid：自己一個 session，關掉終端機也不會被一起結束；PID 由包在外面的 bash 寫進 PID_FILE 後 exec 成 python
nohup setsid bash -c 'echo $$ > "$0"; exec "$@"' "$PID_FILE" \
    "$PY" -m cloud.main --host 0.0.0.0 --port "$PORT" "$@" >> "$SERVER_LOG" 2>&1 < /dev/null &
for ((i = 0; i < 50; i++)); do
    [ -s "$PID_FILE" ] && break
    sleep 0.1
done
SERVER_PID=$(cat "$PID_FILE" 2>/dev/null || true)
[[ "$SERVER_PID" =~ ^[0-9]+$ ]] || lc_die "伺服器沒有啟動，請看 $SERVER_LOG"
lc_info "伺服器 PID $SERVER_PID，等待模型載入（第一次約 1～3 分鐘，最多等 $START_TIMEOUT 秒）…"

# ── 7. 等 /healthz 回報全部就緒 ──────────────────────────────────────────────
rc=0
"$PY" - "$PORT" "$SERVER_PID" "$START_TIMEOUT" <<'PYEOF' || rc=$?
import json
import sys
import time
import urllib.request

port, pid, timeout = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
names = {"llm": "語言模型", "stt": "語音辨識", "tts": "朗讀"}


def alive() -> bool:
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


start = time.monotonic()
shown, last_print = None, 0.0
while True:
    elapsed = time.monotonic() - start
    if not alive():
        print("伺服器已經結束（啟動失敗）。")
        sys.exit(2)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=3) as r:
            health = json.loads(r.read().decode("utf-8"))
    except Exception:
        health = None
    if health is None:
        line = "網頁伺服器啟動中"
        states = {}
    else:
        states = {k: str(health.get(k, "?")) for k in names}
        line = "　".join(f"{names[k]}：{v}" for k, v in states.items())
    now = time.monotonic()
    if line != shown or now - last_print >= 15:
        print(f"  [{int(elapsed):4d} 秒] {line}", flush=True)
        shown, last_print = line, now
    if states and all(v.startswith("就緒") for v in states.values()):
        sys.exit(0)
    if any(v.startswith("失敗") for v in states.values()):
        sys.exit(3)
    if elapsed > timeout:
        print(f"等了 {int(timeout)} 秒還沒就緒。")
        sys.exit(1)
    time.sleep(2)
PYEOF

URL=$(lc_url "$PORT")
if [ "$rc" -ne 0 ]; then
    echo
    lc_err "伺服器沒有完全就緒。server.log 最後 30 行："
    tail -n 30 "$SERVER_LOG" 2>/dev/null | sed 's/^/    /' || true
    if [ -s "$DATA_DIR/app.log" ]; then
        lc_info "app.log 最後 10 行："
        tail -n 10 "$DATA_DIR/app.log" 2>/dev/null | sed 's/^/    /' || true
    fi
    lc_info "引擎的紀錄：$DATA_DIR/llama-server.log、$DATA_DIR/whisper-server-*.log"
    echo
    if lc_alive "$SERVER_PID"; then
        lc_info "伺服器仍在執行（$URL），部分功能可能不能用。"
        lc_info "完整紀錄：tail -n 100 $SERVER_LOG　停止：bash cloud/stop.sh"
    else
        lc_info "完整紀錄：tail -n 100 $SERVER_LOG"
    fi
    exit 1
fi

echo
lc_info "================================================================"
lc_info " 小賈維斯雲端版已就緒，用瀏覽器打開："
lc_info ""
lc_info "   $URL"
lc_info ""
if [ -z "${RUNPOD_POD_ID:-}" ]; then
    lc_info " （不是在 RunPod 上？瀏覽器只在 HTTPS 或 localhost 允許使用麥克風。）"
fi
lc_info " 看紀錄：tail -f $SERVER_LOG（按 Ctrl+C 離開）"
lc_info " 停止：  bash cloud/stop.sh"
lc_info "================================================================"
