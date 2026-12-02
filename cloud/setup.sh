#!/usr/bin/env bash
# 小賈維斯雲端版：一次性安裝。第一次約 20～40 分鐘；可以重複執行，已完成的步驟會自動略過。
#
#   cd /workspace/localchat && bash cloud/setup.sh
#
# 會做的事：安裝系統套件 → uv＋Python 3.12＋Python 套件 → 編譯 llama.cpp 與 whisper.cpp（CUDA）→ 下載模型。
# 畫面上的訊息同時寫進 /workspace/localchat-data/setup.log。
#
# 可用環境變數調整（寫在指令前面，例如 FORCE_BUILD=1 bash cloud/setup.sh）：
#   FORCE_BUILD=1     即使已經編譯過，也重新編譯 llama.cpp 與 whisper.cpp
#   SKIP_MODELS=1     不下載模型（start.sh 啟動前也會自動補下載缺少的模型）
#   LLM_MODEL=0.8b    下載 0.8B 語言模型（預設依 config.py 的 MODEL，也就是 4b）
#   CUDA_ARCH=89      顯示卡架構（CMAKE_CUDA_ARCHITECTURES）；預設 native＝這台 pod 的顯示卡
#   BUILD_CPU=1       另外編譯 CPU 版 llama-server（沒有顯示卡時的後備，平常用不到）
#   BUILD_JOBS=8      同時編譯幾個檔案（預設依 CPU 數與記憶體自動決定）
#
# 路徑（程式、模型、資料、引擎、編譯暫存、工具）在 cloud/common.sh 最上面設定。
set -Eeuo pipefail

# ── 固定的版本（每次裝出來都一樣）─────────────────────────────────────────────
LLAMA_TAG="b12651"       # llama.cpp：與桌面版相同；需要 --spec-type draft-mtp（Qwen3.5 MTP）
WHISPER_TAG="v1.9.6"     # whisper.cpp
PYTHON_VERSION="3.12"
UV_VERSION="0.13.8"
UV_SHA256="5acfd9177cfecf0bf87578f059728215ccc884388988f55f7a65041b57387d91"   # uv-x86_64-unknown-linux-gnu.tar.gz
CMAKE_VERSION="4.4.4"    # 從 PyPI 安裝：Ubuntu 22.04 內建的 cmake 3.22 不支援 CUDA 的 native 架構
NINJA_VERSION="1.13.2"

# 編譯時要用的系統套件（執行時用的在 common.sh 的 RUNTIME_PKGS）
BUILD_PKGS="build-essential git curl ca-certificates pkg-config"

# shellcheck source=cloud/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

FORCE_BUILD="${FORCE_BUILD:-0}"
SKIP_MODELS="${SKIP_MODELS:-0}"
BUILD_CPU="${BUILD_CPU:-0}"
CUDA_ARCH="${CUDA_ARCH:-${CUDAARCHS:-native}}"
SETUP_LOG="$DATA_DIR/setup.log"
STEP=0
STEPS=7

step() {
    STEP=$((STEP + 1))
    printf '\n[%d/%d] %s（已用 %d 分 %02d 秒）\n' "$STEP" "$STEPS" "$1" $((SECONDS / 60)) $((SECONDS % 60))
}

on_error() {
    local code=$? line=$1
    printf '\n安裝失敗（setup.sh 第 %s 行，結束碼 %s）。\n' "$line" "$code" >&2
    printf '完整紀錄：%s\n修正問題後再執行一次 bash cloud/setup.sh 即可，已完成的步驟會略過。\n' "$SETUP_LOG" >&2
}

# 同時編譯幾個檔案：容器裡 nproc 常會回報整台主機的 CPU 數，所以也看 cgroup 的限制；
# 編譯 CUDA 每個工作約需 3 GB 記憶體，記憶體不夠時再減少。
detect_jobs() {
    local cpus q="" p="" lim mem f
    cpus=$(nproc 2>/dev/null || echo 4)
    if [ -r /sys/fs/cgroup/cpu.max ]; then
        read -r q p < /sys/fs/cgroup/cpu.max || true
    elif [ -r /sys/fs/cgroup/cpu/cpu.cfs_quota_us ]; then
        q=$(cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us 2>/dev/null || true)
        p=$(cat /sys/fs/cgroup/cpu/cpu.cfs_period_us 2>/dev/null || true)
    fi
    if [[ "$q" =~ ^[0-9]+$ ]] && [[ "$p" =~ ^[0-9]+$ ]] && [ "$q" -gt 0 ] && [ "$p" -gt 0 ]; then
        lim=$(((q + p - 1) / p))
        [ "$lim" -lt "$cpus" ] && cpus=$lim
    fi
    mem=$(($(awk '/^MemTotal:/ {print $2}' /proc/meminfo) * 1024))
    for f in /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory/memory.limit_in_bytes; do
        [ -r "$f" ] || continue
        lim=$(cat "$f" 2>/dev/null || true)
        if [[ "$lim" =~ ^[0-9]+$ ]] && [ "$lim" -lt "$mem" ]; then mem=$lim; fi
    done
    lim=$((mem / (3 * 1024 * 1024 * 1024)))
    [ "$lim" -lt 1 ] && lim=1
    [ "$lim" -lt "$cpus" ] && cpus=$lim
    [ "$cpus" -lt 1 ] && cpus=1
    echo "$cpus"
}

find_nvcc() {   # 找不到時輸出空字串
    local d
    if command -v nvcc >/dev/null 2>&1; then command -v nvcc; return 0; fi
    for d in "${CUDA_HOME:-}" /usr/local/cuda /usr/local/cuda-*; do
        if [ -n "$d" ] && [ -x "$d/bin/nvcc" ]; then echo "$d/bin/nvcc"; return 0; fi
    done
    return 0
}

gitq() { git -c advice.detachedHead=false -c safe.directory='*' "$@"; }

# 取得指定版本的原始碼（已經有就只切換版本）
fetch_source() {   # url tag dir
    local url=$1 tag=$2 dir=$3 cur
    if [ -d "$dir/.git" ]; then
        cur=$(gitq -C "$dir" describe --tags --exact-match 2>/dev/null || true)
        if [ "$cur" = "$tag" ]; then
            lc_info "  原始碼已是 $tag"
            return 0
        fi
        lc_info "  切換原始碼到 $tag…"
        if gitq -C "$dir" fetch -q --depth 1 origin "refs/tags/$tag:refs/tags/$tag" \
            && gitq -C "$dir" checkout -q -f "$tag"; then
            return 0
        fi
        lc_warn "切換失敗，重新下載原始碼。"
    fi
    rm -rf "$dir"
    mkdir -p "$(dirname "$dir")"
    lc_info "  下載原始碼 $url（$tag）…"
    gitq clone -q --depth 1 --branch "$tag" "$url" "$dir"
}

# 需要（重新）編譯時回傳 0，並說明原因
need_build() {   # bin tag
    local bin=$1 tag=$2 info
    info="$(dirname "$bin")/BUILD_INFO"
    if [ "$FORCE_BUILD" = 1 ]; then lc_info "  FORCE_BUILD=1，重新編譯。"; return 0; fi
    if [ ! -x "$bin" ]; then return 0; fi
    if [ "$(lc_stamp_get "$info" tag)" != "$tag" ]; then
        lc_info "  已編譯的版本（$(lc_stamp_get "$info" tag)）不是 $tag，重新編譯。"; return 0
    fi
    if [ "$(lc_stamp_get "$info" cuda_arch)" != "$CUDA_ARCH" ]; then
        lc_info "  顯示卡架構設定改變（$(lc_stamp_get "$info" cuda_arch) → $CUDA_ARCH），重新編譯。"; return 0
    fi
    if lc_gpu_changed "$info"; then
        lc_info "  顯示卡型號換了（運算能力 $(lc_stamp_get "$info" gpu_cc) → $(lc_gpu_caps)），重新編譯。"; return 0
    fi
    lc_info "  已經編譯過（$tag），略過。要重新編譯請用 FORCE_BUILD=1。"
    return 1
}

write_stamp() {   # bin tag
    {
        echo "tag=$2"
        echo "cuda_arch=$CUDA_ARCH"
        echo "gpu_cc=$(lc_gpu_caps)"
        echo "gpu=$(lc_gpu_names | paste -sd';' -)"
        echo "nvcc=$NVCC_VERSION"
        echo "built=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    } > "$(dirname "$1")/BUILD_INFO"
}

# 共用的 CMake 參數：靜態連結；CPU 部分用一般伺服器 CPU 都有的 AVX2 指令集（不用 native），
# 這樣同一份編譯結果搬到別台主機（例如 Network Volume 接到別的 pod）也能執行。
common_cmake_args() {
    printf '%s\n' -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
        -DGGML_NATIVE=OFF -DGGML_SSE42=ON -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON
}

cuda_cmake_args() {
    printf '%s\n' -DGGML_CUDA=ON "-DCMAKE_CUDA_ARCHITECTURES=$CUDA_ARCH" "-DCMAKE_CUDA_COMPILER=$NVCC"
}

build_llama() {   # cuda|cpu
    local kind=$1 src="$BUILD_DIR/llama.cpp" b bin
    local -a args
    b="$src/build-$kind"
    bin="$ENGINE_DIR/llama-$kind/llama-server"
    need_build "$bin" "$LLAMA_TAG" || return 0
    fetch_source https://github.com/ggml-org/llama.cpp.git "$LLAMA_TAG" "$src"
    [ "$FORCE_BUILD" = 1 ] && rm -rf "$b"
    mapfile -t args < <(common_cmake_args)
    if [ "$kind" = cuda ]; then mapfile -t -O "${#args[@]}" args < <(cuda_cmake_args); else args+=(-DGGML_CUDA=OFF); fi
    # LLAMA_CURL 在 b12651 已經廢除（只會出現一行警告）；LLAMA_OPENSSL=OFF：本機用不到 HTTPS；
    # LLAMA_USE_PREBUILT_UI=OFF：不下載 llama-server 自帶的網頁介面（用不到）。
    args+=(-DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_UI=OFF
           -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF "-DLLAMA_BUILD_NUMBER=${LLAMA_TAG#b}")
    lc_info "  設定 llama.cpp（$kind）…"
    env -u SOURCE_DATE_EPOCH cmake -S "$src" -B "$b" "${args[@]}"
    lc_info "  編譯 llama-server（$kind，同時 $JOBS 個工作；CUDA 版約 10～20 分鐘）…"
    cmake --build "$b" --target llama-server -j "$JOBS"
    install -D -m 755 "$b/bin/llama-server" "$bin"
    write_stamp "$bin" "$LLAMA_TAG"
    lc_info "  完成：$bin"
}

build_whisper() {
    local src="$BUILD_DIR/whisper.cpp" b bin
    local -a args
    b="$src/build-cuda"
    bin="$ENGINE_DIR/whisper/whisper-server"
    need_build "$bin" "$WHISPER_TAG" || return 0
    fetch_source https://github.com/ggml-org/whisper.cpp.git "$WHISPER_TAG" "$src"
    [ "$FORCE_BUILD" = 1 ] && rm -rf "$b"
    mapfile -t args < <(common_cmake_args; cuda_cmake_args)
    args+=(-DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON -DWHISPER_BUILD_SERVER=ON
           -DWHISPER_SDL2=OFF -DWHISPER_CURL=OFF)
    lc_info "  設定 whisper.cpp…"
    env -u SOURCE_DATE_EPOCH cmake -S "$src" -B "$b" "${args[@]}"
    lc_info "  編譯 whisper-server（同時 $JOBS 個工作；約 5～15 分鐘）…"
    cmake --build "$b" --target whisper-server -j "$JOBS"
    install -D -m 755 "$b/bin/whisper-server" "$bin"
    write_stamp "$bin" "$WHISPER_TAG"
    lc_info "  完成：$bin"
}

check_llama() {
    local bin="$ENGINE_DIR/llama-cuda/llama-server" out re help
    out=$("$bin" --list-devices 2>&1 || true)
    printf '%s\n' "$out" | sed 's/^/    /'
    re=$'(^|\n)[[:space:]]*CUDA[0-9]+:'
    if [[ "$out" =~ $re ]]; then
        lc_info "  llama-server 看得到 CUDA 顯示卡。"
    else
        lc_warn "llama-server 看不到 CUDA 顯示卡（上面沒有 CUDA0: 這一行）。伺服器會改用很慢的 CPU，或無法啟動。"
    fi
    help=$("$bin" --help 2>&1 || true)
    [[ "$help" == *draft-mtp* ]] || lc_warn "這個 llama-server 不支援 --spec-type draft-mtp。"
}

check_whisper() {
    local out
    out=$("$ENGINE_DIR/whisper/whisper-server" --help 2>&1 || true)
    if [[ "$out" == *"--suppress-nst"* ]]; then
        lc_info "  whisper-server 可以執行。"
    else
        lc_warn "whisper-server --help 的輸出不如預期："
        printf '%s\n' "$out" | tail -n 5 | sed 's/^/    /'
    fi
}

install_uv() {
    local cur tmp url
    cur=$("$UV" --version 2>/dev/null || true)
    if [[ "$cur" == "uv $UV_VERSION"* ]]; then
        lc_info "  uv $UV_VERSION 已安裝。"
        return 0
    fi
    lc_info "  下載 uv $UV_VERSION…"
    url="https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-x86_64-unknown-linux-gnu.tar.gz"
    tmp=$(mktemp -d)
    curl -fsSL --retry 3 -o "$tmp/uv.tar.gz" "$url"
    echo "$UV_SHA256  $tmp/uv.tar.gz" | sha256sum -c --quiet -
    tar -xzf "$tmp/uv.tar.gz" -C "$tmp"
    install -D -m 755 "$tmp/uv-x86_64-unknown-linux-gnu/uv" "$UV"
    rm -rf "$tmp"
}

# 建立（或修好）Python 虛擬環境；版本不對或壞掉就重建
ensure_venv() {   # dir
    local dir=$1
    if "$dir/bin/python" -c "import sys; sys.exit(sys.version_info[:2] != (${PYTHON_VERSION/./, }))" 2>/dev/null; then
        return 0
    fi
    rm -rf "$dir"
    "$UV" venv -q --python "$PYTHON_VERSION" "$dir"
}

main() {
    mkdir -p "$DATA_DIR"
    exec > >(tee -a "$SETUP_LOG") 2>&1
    trap 'on_error $LINENO' ERR
    lc_export_env

    printf '\n======== 小賈維斯雲端版安裝  %s ========\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')"
    lc_info "程式：$CODE_DIR"
    lc_info "模型：$MODELS_DIR"
    lc_info "資料：$DATA_DIR"
    lc_info "引擎：$ENGINE_DIR（編譯暫存：$BUILD_DIR，工具：$TOOLS_DIR）"

    # ── 1. 檢查環境 ──────────────────────────────────────────────────────────
    step "檢查環境"
    [ -f "$CODE_DIR/config.py" ] && [ -f "$CODE_DIR/app/downloader.py" ] \
        || lc_die "$CODE_DIR 裡找不到程式檔（config.py、app/）。請在解壓縮後的資料夾裡執行：bash cloud/setup.sh"
    lc_fix_perms
    [ "$(uname -m)" = "x86_64" ] || lc_die "只支援 x86_64 的機器（這台是 $(uname -m)）。"
    local glibc
    glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null || echo "glibc 0.0")
    glibc=${glibc#glibc }
    lc_info "  系統：$( . /etc/os-release 2>/dev/null && echo "${PRETTY_NAME:-Linux}" || echo Linux)（glibc $glibc）"
    if [ "$(printf '%s\n2.34\n' "$glibc" | sort -V | sed -n 1p)" != "2.34" ]; then
        lc_die "系統太舊（glibc $glibc）。PySide6 6.12 需要 Ubuntu 22.04 以上，請改用較新的 PyTorch 範本。"
    fi
    if [ "$(id -u)" -ne 0 ] && ! command -v sudo >/dev/null 2>&1; then
        lc_die "需要用 root 執行（RunPod 的 JupyterLab 終端機預設就是 root）。"
    fi
    if command -v nvidia-smi >/dev/null 2>&1 && [ -n "$(lc_gpu_caps)" ]; then
        lc_info "  顯示卡：$(lc_gpu_names | paste -sd';' -)（運算能力 $(lc_gpu_caps)）"
    else
        [ "$CUDA_ARCH" = "native" ] && lc_die "看不到顯示卡（nvidia-smi 失敗）。請確認 pod 有 GPU；或用 CUDA_ARCH=89 之類指定架構後再編譯。"
        lc_warn "看不到顯示卡，照 CUDA_ARCH=$CUDA_ARCH 編譯。"
    fi
    NVCC=$(find_nvcc)
    [ -n "$NVCC" ] || lc_die "找不到 CUDA 編譯器 nvcc。請改用 RunPod 官方 PyTorch 範本（內含 CUDA devel 工具）。"
    PATH="$(dirname "$NVCC"):$PATH"
    export PATH CUDACXX="$NVCC"
    if [ -d "$(dirname "$(dirname "$NVCC")")/lib64" ]; then   # 給編譯完的檢查（--list-devices）找 libcudart
        export LD_LIBRARY_PATH="$(dirname "$(dirname "$NVCC")")/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    fi
    NVCC_VERSION=$("$NVCC" --version 2>/dev/null | sed -n 's/.*release \([0-9.]*\).*/\1/p' || true)
    lc_info "  CUDA 編譯器：$NVCC（CUDA $NVCC_VERSION）"
    JOBS="${BUILD_JOBS:-$(detect_jobs)}"
    lc_info "  編譯時同時執行 $JOBS 個工作。"
    mkdir -p "$MODELS_DIR" "$ENGINE_DIR" "$BUILD_DIR" "$TOOLS_DIR"
    local avail
    avail=$(df -Pk "$MODELS_DIR" | awk 'NR == 2 {print int($4 / 1048576)}')
    lc_info "  $MODELS_DIR 所在磁碟剩 ${avail} GB。"
    [ "${avail:-0}" -ge 15 ] || lc_warn "磁碟空間可能不夠（建議至少 15 GB 可用；整套約需 12 GB）。"

    # ── 2. 系統套件 ──────────────────────────────────────────────────────────
    step "安裝系統套件（編譯工具、Qt 需要的程式庫、時區資料）"
    # shellcheck disable=SC2086  # 刻意拆成多個參數
    lc_apt_install $BUILD_PKGS $RUNTIME_PKGS

    # ── 3. Python ────────────────────────────────────────────────────────────
    step "安裝 uv、Python $PYTHON_VERSION 與 Python 套件"
    install_uv
    "$UV" python install -q "$PYTHON_VERSION"
    ensure_venv "$VENV"
    lc_info "  安裝 Python 套件（cloud/requirements.txt；yt-dlp 每次都會更新到最新版）…"
    "$UV" pip install -q --python "$PY" -r "$CODE_DIR/cloud/requirements.txt" --upgrade-package yt-dlp
    ensure_venv "$TOOLS_DIR/buildenv"
    "$UV" pip install -q --python "$TOOLS_DIR/buildenv/bin/python" "cmake==$CMAKE_VERSION" "ninja==$NINJA_VERSION"
    export PATH="$TOOLS_DIR/buildenv/bin:$PATH"
    lc_info "  $("$PY" --version)，$(cmake --version | sed -n 1p)，ninja $(ninja --version)"

    # ── 4. 檢查 Qt ───────────────────────────────────────────────────────────
    step "檢查 Python 套件與 Qt（offscreen，不顯示視窗）"
    lc_ensure_runtime
    "$PY" - <<'PYEOF'
import sys
from importlib.metadata import version

import aiohttp, numpy, opencc, pypinyin, sherpa_onnx, yt_dlp  # noqa: F401
from PySide6 import QtMultimedia, QtWidgets  # noqa: F401

app = QtWidgets.QApplication([])
print(f"  Python {sys.version.split()[0]}、PySide6 {version('PySide6')}（Qt 平台：{app.platformName()}）、"
      f"sherpa-onnx {version('sherpa-onnx')}、numpy {version('numpy')}、aiohttp {version('aiohttp')}、"
      f"yt-dlp {version('yt-dlp')}")
PYEOF

    # ── 5. llama.cpp ─────────────────────────────────────────────────────────
    step "編譯 llama.cpp $LLAMA_TAG（CUDA，架構 $CUDA_ARCH）"
    build_llama cuda
    check_llama
    if [ "$BUILD_CPU" = 1 ]; then
        lc_info "  另外編譯 CPU 版（BUILD_CPU=1）…"
        build_llama cpu
    fi

    # ── 6. whisper.cpp ───────────────────────────────────────────────────────
    step "編譯 whisper.cpp $WHISPER_TAG（CUDA，架構 $CUDA_ARCH）"
    build_whisper
    check_whisper
    lc_ensure_runtime

    # ── 7. 模型 ──────────────────────────────────────────────────────────────
    step "下載模型（約 4.2 GB）"
    if [ "$SKIP_MODELS" = 1 ]; then
        lc_info "  略過（SKIP_MODELS=1）。start.sh 啟動前會自動補下載。"
    else
        "$PY" "$CODE_DIR/cloud/fetch_models.py" ${LLM_MODEL:+--model "$LLM_MODEL"}
    fi

    printf '\n安裝完成（共 %d 分 %02d 秒）。\n' $((SECONDS / 60)) $((SECONDS % 60))
    lc_info "下一步，啟動伺服器：bash cloud/start.sh"
}

# 被 source 時（例如測試）只載入函式，不執行安裝
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
