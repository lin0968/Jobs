#!/usr/bin/env bash
# 小賈維斯雲端版：Cloudflare Tunnel，讓自己的網域（例如 https://app.ssun.tw）連到這台 pod。
#
#   bash cloud/tunnel.sh            啟動（已經在執行就不動）
#   bash cloud/tunnel.sh restart    重新啟動（換了權杖之後用）
#   bash cloud/tunnel.sh stop       停止
#   bash cloud/tunnel.sh status     看是否已連上 Cloudflare
#   bash cloud/tunnel.sh install    只下載 cloudflared
#
# 權杖：Cloudflare 網頁「Tunnels → 建立 Tunnel」後，安裝指令 --token 後面那一長串，
#   存成 $DATA_DIR/cloudflared.token（只放權杖一行；chmod 600）。沒有這個檔案時什麼都不做。
#   權杖等於這個 Tunnel 的密碼，不要放進程式碼或 git。
# 網址對應（app.ssun.tw → http://localhost:8000）在 Cloudflare 網頁的 Tunnel 設定裡，不在這台機器上。
# cloudflared 執行檔放在 $TOOLS_DIR/bin（/workspace 上，重開機不用重新下載）；第一次會自動從 Cloudflare 的 GitHub 下載。
# boot.sh 開機時會先啟動它；stop.sh／start.sh 重新啟動伺服器時不會動到它（伺服器重啟期間網址會暫時回 502）。
# 紀錄在 $DATA_DIR/cloudflared.log。
set -Eeuo pipefail

# shellcheck source=cloud/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

CF_TOKEN_FILE="${CF_TOKEN_FILE:-$DATA_DIR/cloudflared.token}"
CF_BIN="${CF_BIN:-$TOOLS_DIR/bin/cloudflared}"
CF_LOG="$DATA_DIR/cloudflared.log"
CF_PID_FILE="$DATA_DIR/cloudflared.pid"
CF_METRICS="127.0.0.1:20241"

cf_pid() {   # 正在執行的 cloudflared 的 PID（沒有就回傳 1）
    local p
    p=$(cat "$CF_PID_FILE" 2>/dev/null || true)
    [[ "$p" =~ ^[0-9]+$ ]] && lc_alive "$p" \
        && [[ "$(tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null || true)" == *cloudflared* ]] \
        && { printf '%s\n' "$p"; return 0; }
    p=$(lc_find_pids "$CF_BIN tunnel")
    p="${p%%$'\n'*}"
    [ -n "$p" ] && { printf '%s\n' "$p"; return 0; }
    return 1
}

cf_ready() {   # 已經和 Cloudflare 建立連線（cloudflared 的 /ready 回 200）
    (exec 3<>"/dev/tcp/${CF_METRICS%:*}/${CF_METRICS#*:}" \
        && printf 'GET /ready HTTP/1.0\r\nHost: localhost\r\n\r\n' >&3 \
        && head -n 1 <&3 | grep -q ' 200') 2>/dev/null
}

cf_install() {
    [ -x "$CF_BIN" ] && return 0
    local arch url tmp
    case "$(uname -m)" in
        x86_64 | amd64) arch=amd64 ;;
        aarch64 | arm64) arch=arm64 ;;
        *) lc_die "不支援的 CPU 架構：$(uname -m)" ;;
    esac
    url="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$arch"
    mkdir -p "$(dirname "$CF_BIN")"
    tmp="$CF_BIN.download"
    lc_info "下載 cloudflared（$url）…"
    if command -v curl > /dev/null 2>&1; then
        curl -fsSL --retry 3 -o "$tmp" "$url" || lc_die "cloudflared 下載失敗。"
    elif [ -x "$PY" ]; then
        "$PY" -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])' "$url" "$tmp" \
            || lc_die "cloudflared 下載失敗。"
    else
        lc_die "沒有 curl 也沒有 Python，無法下載 cloudflared。"
    fi
    chmod 755 "$tmp"
    "$tmp" --version > /dev/null 2>&1 || { rm -f "$tmp"; lc_die "下載的 cloudflared 不能執行。"; }
    mv -f "$tmp" "$CF_BIN"
    lc_info "已安裝 $("$CF_BIN" --version 2>&1 | head -n 1)"
}

cf_stop() {
    local p
    p=$(cf_pid) || { lc_info "Tunnel 沒有在執行。"; rm -f "$CF_PID_FILE"; return 0; }
    lc_kill_wait 10 "Cloudflare Tunnel" "$p"
    rm -f "$CF_PID_FILE"
}

cf_start() {
    local p i
    if p=$(cf_pid); then
        lc_info "Cloudflare Tunnel 已經在執行（PID $p）。要重新啟動：bash cloud/tunnel.sh restart"
        return 0
    fi
    if [ ! -s "$CF_TOKEN_FILE" ]; then
        lc_info "沒有 $CF_TOKEN_FILE，不啟動 Cloudflare Tunnel（只用 RunPod 網址）。"
        return 0
    fi
    chmod 600 "$CF_TOKEN_FILE" 2>/dev/null || true
    cf_install
    mkdir -p "$DATA_DIR"
    [ -f "$CF_LOG" ] && mv -f "$CF_LOG" "$CF_LOG.1"
    rm -f "$CF_PID_FILE"
    lc_info "啟動 Cloudflare Tunnel（紀錄寫在 $CF_LOG）…"
    # 權杖用環境變數傳入，不放在命令列（ps 看得到命令列）
    nohup setsid bash -c 'echo $$ > "$0"; TUNNEL_TOKEN=$(tr -d " \r\n" < "$1"); export TUNNEL_TOKEN; shift; exec "$@"' \
        "$CF_PID_FILE" "$CF_TOKEN_FILE" \
        "$CF_BIN" tunnel --no-autoupdate --metrics "$CF_METRICS" run >> "$CF_LOG" 2>&1 < /dev/null &
    for ((i = 0; i < 60; i++)); do
        if cf_ready; then
            lc_info "Cloudflare Tunnel 已連上（PID $(cf_pid || echo ?)）。"
            return 0
        fi
        cf_pid > /dev/null || break
        sleep 0.5
    done
    if cf_pid > /dev/null; then
        lc_warn "Cloudflare Tunnel 已啟動但 30 秒內還沒連上，會在背景繼續重試。紀錄：tail -n 30 $CF_LOG"
        return 0
    fi
    lc_err "Cloudflare Tunnel 啟動失敗。$CF_LOG 最後 20 行："
    tail -n 20 "$CF_LOG" 2>/dev/null | sed 's/^/    /' || true
    return 1
}

case "${1:-start}" in
    start) cf_start ;;
    stop) cf_stop ;;
    restart) cf_stop; cf_start ;;
    install) cf_install; "$CF_BIN" --version ;;
    status)
        if p=$(cf_pid); then
            if cf_ready; then lc_info "Cloudflare Tunnel 執行中、已連上（PID $p）。"
            else lc_info "Cloudflare Tunnel 執行中、還沒連上（PID $p）。紀錄：tail -n 30 $CF_LOG"; fi
        else
            lc_info "Cloudflare Tunnel 沒有在執行。"
            exit 1
        fi
        ;;
    *) lc_die "用法：bash cloud/tunnel.sh [start|stop|restart|status|install]" ;;
esac
