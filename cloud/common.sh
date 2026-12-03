# shellcheck shell=bash
# 小賈維斯雲端版：setup.sh、start.sh、stop.sh 共用的設定與函式。
# 由那三個腳本用 source 載入，不要直接執行。

# ── 路徑設定 ──────────────────────────────────────────────────────────────────
# 全部放在 /workspace（RunPod 的永久磁碟）底下：pod 停止再開機後都還在。
# 每一項都可以用同名的環境變數覆寫，例如：DATA_DIR=/workspace/test-data bash cloud/start.sh
CODE_DIR="${CODE_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"  # 程式（解壓縮的位置，預設 /workspace/localchat）
MODELS_DIR="${MODELS_DIR:-/workspace/localchat-models}"   # 模型檔（約 4.2 GB）
DATA_DIR="${DATA_DIR:-/workspace/localchat-data}"         # 帳號資料庫、各帳號資料、紀錄檔
ENGINE_DIR="${ENGINE_DIR:-/workspace/localchat-engine}"   # 編譯好的 llama-server、whisper-server
BUILD_DIR="${BUILD_DIR:-/workspace/localchat-build}"      # llama.cpp、whisper.cpp 原始碼與編譯暫存
TOOLS_DIR="${TOOLS_DIR:-/workspace/localchat-tools}"      # uv、Python 3.12、cmake（放這裡 pod 重開機後才不會消失）
VENV="${VENV:-$CODE_DIR/.venv}"                           # Python 虛擬環境
LOCALCHAT_PORT="${LOCALCHAT_PORT:-8000}"                  # 網頁伺服器的連接埠（RunPod 要開放同一個 HTTP 連接埠）

PY="$VENV/bin/python"
UV="$TOOLS_DIR/bin/uv"
SERVER_LOG="$DATA_DIR/server.log"
PID_FILE="$DATA_DIR/server.pid"

# 執行時需要的系統程式庫（Ubuntu 套件名稱）。
# Qt（PySide6 6.12 的 QtGui、QtWidgets、QtMultimedia＋FFmpeg 外掛、offscreen 平台外掛）實際連結的外部程式庫：
#   libGL libEGL libX11 libXext libXrandr libxkbcommon libfontconfig libfreetype libdbus-1 libglib-2.0
#   libgthread-2.0 libpulse libdrm libbrotlidec libbz2 libgssapi_krb5 libzstd libz
# 另外：llama.cpp／whisper.cpp 的 OpenMP（libgomp1）、時區資料（tzdata，TZ=Asia/Taipei 需要）。
# 注意：RunPod 的「容器磁碟」在 pod 停止後會重置，這些套件會不見；start.sh 每次啟動前會檢查並自動補裝。
RUNTIME_PKGS="libgl1 libegl1 libx11-6 libxext6 libxrandr2 libxkbcommon0 libfontconfig1 libfreetype6
fonts-dejavu-core libdbus-1-3 libglib2.0-0 libpulse0 libdrm2 libbrotli1 libbz2-1.0 libgssapi-krb5-2 libzstd1
zlib1g libgomp1 tzdata ca-certificates curl procps"

# ── 訊息 ──────────────────────────────────────────────────────────────────────
lc_info() { printf '%s\n' "$*"; }
lc_warn() { printf '注意：%s\n' "$*" >&2; }
lc_err()  { printf '錯誤：%s\n' "$*" >&2; }
lc_die()  { lc_err "$*"; exit 1; }

# ── 環境變數 ──────────────────────────────────────────────────────────────────
lc_export_env() {
    # 自己的設定（例如 Google 登入的 LOCALCHAT_GOOGLE_CLIENT_ID）：寫在 $DATA_DIR/cloud.env，一行一個「名稱=值」；
    # 放在 /workspace 上，重開機、開機自動啟動都會帶入（見 README-cloud.md「登入方式」）
    if [ -f "$DATA_DIR/cloud.env" ]; then
        set -a
        # shellcheck disable=SC1091
        . "$DATA_DIR/cloud.env"
        set +a
    fi
    export LOCALCHAT_ENGINE="$ENGINE_DIR" LOCALCHAT_MODELS="$MODELS_DIR" LOCALCHAT_DATA="$DATA_DIR"
    export TZ="Asia/Taipei"                 # 所有使用者共用同一個時區
    export QT_QPA_PLATFORM="offscreen"      # 用到 Qt 但不顯示視窗
    export PYTHONUNBUFFERED=1 PYTHONIOENCODING="utf-8"
    export LANG="${LANG:-C.UTF-8}"
    export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp/runtime-$(id -u)}"
    mkdir -p "$XDG_RUNTIME_DIR" 2>/dev/null && chmod 700 "$XDG_RUNTIME_DIR" 2>/dev/null || true
    if [ -f /etc/ssl/certs/ca-certificates.crt ]; then
        export SSL_CERT_FILE="${SSL_CERT_FILE:-/etc/ssl/certs/ca-certificates.crt}"
    fi
    # CUDA 執行階段程式庫（libcudart、libcublas）在 CUDA 工具包的 lib64 裡
    local d
    for d in "${CUDA_HOME:+$CUDA_HOME/lib64}" /usr/local/cuda/lib64; do
        [ -n "$d" ] && [ -d "$d" ] || continue
        case ":${LD_LIBRARY_PATH:-}:" in
            *":$d:"*) ;;
            *) LD_LIBRARY_PATH="$d${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" ;;
        esac
    done
    export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"
    # uv 與它安裝的 Python 都放在永久磁碟
    export UV_PYTHON_INSTALL_DIR="$TOOLS_DIR/python" UV_CACHE_DIR="$TOOLS_DIR/cache"
    export UV_PYTHON_PREFERENCE="only-managed" UV_LINK_MODE="copy" UV_PYTHON_INSTALL_BIN=0 UV_NO_PROGRESS=1
}

# ── 系統套件 ──────────────────────────────────────────────────────────────────
# 安裝 apt 套件。Ubuntu 24.04 把部分程式庫改名成 xxx-t64，找不到原名時自動改用新名稱。
lc_apt_install() {
    local sudo="" p out
    local -a pkgs=()
    if [ "$(id -u)" -ne 0 ]; then
        command -v sudo >/dev/null 2>&1 || { lc_err "安裝系統套件需要 root 權限（或 sudo）。"; return 1; }
        sudo="sudo"
    fi
    lc_info "  更新套件清單…"
    $sudo env DEBIAN_FRONTEND=noninteractive apt-get update -qq
    for p in "$@"; do
        out=$(apt-cache show "$p" 2>/dev/null || true)
        if [[ "$out" == *"Package: "* ]]; then
            pkgs+=("$p")
            continue
        fi
        out=$(apt-cache show "${p}t64" 2>/dev/null || true)
        if [[ "$out" == *"Package: "* ]]; then
            pkgs+=("${p}t64")
        else
            lc_warn "找不到系統套件 $p，略過。"
        fi
    done
    [ "${#pkgs[@]}" -gt 0 ] || return 0
    lc_info "  安裝：${pkgs[*]}"
    $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
        -o Dpkg::Use-Pty=0 "${pkgs[@]}" >/dev/null
}

# Qt 執行時會載入的程式庫檔案（用來檢查系統程式庫是否齊全）
lc_qt_files() {
    local qt="" d f
    for d in "$VENV"/lib/python3.*/site-packages/PySide6/Qt; do
        [ -d "$d" ] && qt="$d" && break
    done
    [ -n "$qt" ] || return 0
    for f in "$qt"/lib/libQt6{Core,Gui,Widgets,DBus,Network,Multimedia,Concurrent}.so.6 \
             "$qt"/lib/libav{codec,format,util}.so.[0-9]* "$qt"/lib/libsw{resample,scale}.so.[0-9]* \
             "$qt"/plugins/platforms/libqoffscreen.so "$qt"/plugins/multimedia/*.so; do
        if [ -e "$f" ]; then printf '%s\n' "$f"; fi
    done
    return 0
}

# 列出缺少的共用程式庫（每行一個名稱），檢查 Qt 與兩個推論引擎
lc_missing_libs() {
    local f out=""
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        out+=$(ldd "$f" 2>/dev/null | awk '/=> not found/ {print $1}' || true)
        out+=$'\n'
    done < <(lc_qt_files; lc_engine_files)
    printf '%s\n' "$out" | awk 'NF' | sort -u
}

lc_engine_files() {   # 已經編譯好的推論引擎
    local f
    for f in "$ENGINE_DIR"/llama-cuda/llama-server "$ENGINE_DIR"/llama-cpu/llama-server \
             "$ENGINE_DIR"/whisper/whisper-server; do
        if [ -x "$f" ]; then printf '%s\n' "$f"; fi
    done
    return 0
}

# 確認執行需要的系統程式庫都在；pod 重新開機後容器磁碟被重置，這裡會自動補裝。
lc_ensure_runtime() {
    local missing l cuda="" other=""
    missing=$(lc_missing_libs)
    if [ -n "$missing" ] || [ ! -e /usr/share/zoneinfo/Asia/Taipei ]; then
        lc_info "安裝執行需要的系統程式庫（pod 重新開機後第一次啟動會這樣，約 1 分鐘）…"
        # shellcheck disable=SC2086  # 刻意拆成多個參數
        lc_apt_install $RUNTIME_PKGS || return 1
        missing=$(lc_missing_libs)
    fi
    while IFS= read -r l; do
        [ -n "$l" ] || continue
        case "$l" in
            libcuda.so*|libnvidia*) cuda+=" $l (顯示卡驅動)" ;;
            libcudart*|libcublas*|libnvrtc*|libcurand*) cuda+=" $l" ;;
            *) other+=" $l" ;;
        esac
    done <<< "$missing"
    if [ -n "$cuda" ]; then
        lc_err "找不到 CUDA 程式庫：$cuda"
        lc_err "可能是 pod 沒有顯示卡，或換了不同 CUDA 版本的範本。請改用有顯示卡的 pod，或重新編譯：FORCE_BUILD=1 bash cloud/setup.sh"
        return 1
    fi
    if [ -n "$other" ]; then
        lc_err "仍然缺少系統程式庫：$other"
        return 1
    fi
    if [ ! -e /usr/share/zoneinfo/Asia/Taipei ]; then
        lc_warn "沒有時區資料（tzdata），改用固定的 UTC+8。"
        export TZ="CST-8"
    fi
    return 0
}

# ── 顯示卡 ────────────────────────────────────────────────────────────────────
# 目前顯示卡的運算能力（例如 8.9；多張卡用逗號分隔），看不到顯示卡時輸出空字串
lc_gpu_caps() {
    local out
    out=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null) || return 0
    printf '%s\n' "$out" | tr -d ' \r' | awk 'NF' | sort -u | paste -sd, -
}

lc_gpu_names() {
    nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | tr -d '\r' || true
}

# 讀取編譯紀錄（BUILD_INFO，key=value）裡的一個值
lc_stamp_get() {
    local k v
    [ -f "$1" ] || return 0
    while IFS='=' read -r k v; do
        if [ "$k" = "$2" ]; then printf '%s' "$v"; return 0; fi
    done < "$1"
    return 0
}

# 編譯時用 native（只編這台顯示卡的架構）的話，換了不同型號的顯示卡就要重新編譯
lc_gpu_changed() {   # $1 = BUILD_INFO 檔；有變動時回傳 0
    local arch built now
    arch=$(lc_stamp_get "$1" cuda_arch)
    built=$(lc_stamp_get "$1" gpu_cc)
    now=$(lc_gpu_caps)
    [ "$arch" = "native" ] && [ -n "$now" ] && [ -n "$built" ] && [ "$built" != "$now" ]
}

# ── 程序管理 ──────────────────────────────────────────────────────────────────
# 找出命令列含有指定字串的程序（不需要 pgrep）
lc_find_pids() {
    local pat="$1" d cmd pid
    for d in /proc/[0-9]*; do
        pid="${d#/proc/}"
        [ "$pid" = "$$" ] && continue
        [ "$pid" = "${BASHPID:-}" ] && continue
        cmd=$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null) || continue
        case "$cmd" in *"$pat"*) printf '%s\n' "$pid" ;; esac
    done
    return 0
}

lc_alive() {   # 程序還在（不算已結束但還沒被回收的殭屍程序）
    local s
    s=$(cat "/proc/$1/stat" 2>/dev/null) || return 1
    s="${s##*) }"
    [ "${s%% *}" != "Z" ]
}

# 先送 TERM，等最多 $1 秒，還沒結束就強制結束
lc_kill_wait() {
    local wait_s="$1" label="$2" p i alive
    shift 2
    [ "$#" -gt 0 ] || return 0
    lc_info "  停止$label（PID $*）"
    for p in "$@"; do
        kill -TERM -- "-$p" 2>/dev/null || true      # 整個 process group（伺服器是用 setsid 啟動的）
        kill -TERM "$p" 2>/dev/null || true
    done
    for ((i = 0; i < wait_s * 4; i++)); do
        alive=0
        for p in "$@"; do lc_alive "$p" && alive=1; done
        [ "$alive" = 0 ] && return 0
        sleep 0.25
    done
    lc_warn "$label 沒有在 $wait_s 秒內結束，強制結束。"
    for p in "$@"; do
        kill -KILL -- "-$p" 2>/dev/null || true
        kill -KILL "$p" 2>/dev/null || true
    done
    return 0
}

# 停止伺服器與它啟動的 llama-server、whisper-server（包括上次沒有正常結束留下來的）
lc_stop_all() {
    local p
    local -a server=() engines=()
    if [ -f "$PID_FILE" ]; then
        p=$(cat "$PID_FILE" 2>/dev/null || true)
        if [[ "$p" =~ ^[0-9]+$ ]] && lc_alive "$p" \
            && [[ "$(tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null || true)" == *"cloud.main"* ]]; then
            server+=("$p")
        fi
    fi
    while IFS= read -r p; do
        if [ -n "$p" ] && [[ " ${server[*]} " != *" $p "* ]]; then server+=("$p"); fi
    done < <(lc_find_pids "-m cloud.main")
    lc_kill_wait 15 "伺服器" "${server[@]}"
    while IFS= read -r p; do
        if [ -n "$p" ] && lc_alive "$p"; then engines+=("$p"); fi
    done < <(lc_find_pids "$ENGINE_DIR/llama-"; lc_find_pids "$ENGINE_DIR/whisper/whisper-server")
    lc_kill_wait 5 "推論引擎（llama-server／whisper-server）" "${engines[@]}"
    rm -f "$PID_FILE"
    if [ "${#server[@]}" -eq 0 ] && [ "${#engines[@]}" -eq 0 ]; then
        lc_info "  沒有正在執行的伺服器。"
    fi
    return 0
}

# Windows 打包的 tar 檔裡權限是 666（所有人可寫），以 root 解壓縮會照樣保留；改成一般的 644／755
lc_fix_perms() {
    find "$CODE_DIR" -path "$VENV" -prune -o \( -perm -0002 -o -perm -0020 \) -print0 2>/dev/null \
        | xargs -0 -r chmod go-w 2>/dev/null || true
}

lc_port_busy() {   # 有程式在監聽這個連接埠時回傳 0
    (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

lc_url() {   # 給使用者打開的網址
    if [ -n "${RUNPOD_POD_ID:-}" ]; then
        printf 'https://%s-%s.proxy.runpod.net\n' "$RUNPOD_POD_ID" "$1"
    else
        local ip
        ip=$(hostname -I 2>/dev/null | awk '{print $1}' || true)
        printf 'http://%s:%s\n' "${ip:-127.0.0.1}" "$1"
    fi
}
