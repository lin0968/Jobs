#!/usr/bin/env bash
# RunPod 開機時自動啟動小賈維斯雲端版。
#
# pod 的啟動指令（見 README-cloud.md「開機自動啟動」）會在開機時把這個檔案複製成 /post_start.sh，
# RunPod 原本的 /start.sh 開好 SSH 與 JupyterLab 之後就會執行它。
# 程式、引擎、模型、帳號資料都在 /workspace 硬碟上，所以重開機不用重新安裝；
# 系統套件在容器磁碟上會被清掉，cloud/start.sh 會自動補裝。
cd /workspace/localchat || exit 0
# 自己的網域（Cloudflare Tunnel）：有 /workspace/localchat-data/cloudflared.token 才會啟動，見 cloud/tunnel.sh
[ -f cloud/tunnel.sh ] && nohup bash cloud/tunnel.sh > /workspace/tunnel.out 2>&1 < /dev/null &
nohup bash cloud/start.sh > /workspace/start.out 2>&1 < /dev/null &
exit 0
