---
name: research-report
description: 針對一個主題建立研究報告（Markdown 檔），過程中畫面顯示進度。使用者說「幫我寫一份關於 X 的報告」「整理一份 X 的研究資料」時使用。目前只會產生範本草稿。
version: 0.1.0
requires:
  runtimes: [python]
tags: [productivity, document]
---

# 研究報告

## 現況（請如實告知使用者）

目前 `report_create` 只會產生**範本草稿**（標題、章節架構與「待補」標記），**尚未**由 AI 實際蒐集資料與撰寫內容。
回覆使用者時要說清楚「已建立報告草稿，內容還需要補充」，不要說成「報告已經寫好了」。

## 什麼時候用

- 「幫我寫一份關於電動車市場的報告」→ `report_create(topic="電動車市場")`
- 主題不清楚時先問使用者要寫什麼主題。

## 工具

- `report_create(topic)`：`long_running: true`。執行中 agent 顯示 working 卡（UI-12B），
  依序回報 蒐集資料 → 整理大綱 → 撰寫報告內容 → 完成；完成後回傳 `info` 卡（檔名、字數）。
  檔案寫在 `$JOBS_DATA_DIR/reports/<時間>-<主題>.md`。

## 回答風格

- 「好，我先幫你建立『電動車市場』的報告草稿，目前只有章節架構，內容還要再補。」

## TODO

- 接上 model-server（`/v1/chat/completions`）實際撰寫各章節；需要 agent 提供模型存取方式（例如環境變數傳入 base_url），屬於 SPEC 變更，需與 agent 協調。
- 開啟／分享報告檔（例如透過 web-ui 的 docs 應用）。
