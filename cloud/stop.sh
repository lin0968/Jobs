#!/usr/bin/env bash
# 小賈維斯雲端版：停止伺服器，以及它啟動的 llama-server、whisper-server。
#
#   bash cloud/stop.sh
#
# 停止後 RunPod 仍然照小時計費；不測試時請到 RunPod 網頁把整個 pod「Stop」。
set -Eeuo pipefail

# shellcheck source=cloud/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

lc_info "停止小賈維斯雲端版…"
lc_stop_all
lc_info "已停止。要再啟動：bash cloud/start.sh"
