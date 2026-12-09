---
name: system-info
description: 查詢這台電腦（機器人大腦）的系統資訊（作業系統、CPU、記憶體、開機多久、磁碟空間），以及在 Windows 上開啟記事本、小算盤等常用程式。使用者問「你的電腦規格」「硬碟還剩多少」「開機多久了」「幫我打開記事本」時使用。
version: 0.1.0
requires:
  runtimes: [python]
tags: [system]
---

# 系統資訊

## 工具

- `system_info()`：所有平台可用。回傳 `info` 卡（作業系統、架構、CPU 核心數、記憶體、已開機時間、磁碟用量、Python 版本）。
  某平台取不到的項目會直接略過。
- `system_open_app(name)`：**只在 Windows 上註冊**（`platforms: ["windows"]`）。
  只能開啟白名單：記事本（notepad）、小算盤（calc）、小畫家（paint）、檔案總管（explorer）。
  回傳 `quick_done` 卡。白名單以外的程式一律拒絕，請如實告訴使用者目前能開哪些。

## 平台限定技能的寫法（範例說明）

- 技能本身跨平台（不填 `platforms`），其中只有 Windows 能用的工具在工具定義填 `platforms: ["windows"]`；
  agent 在其他平台載入時會略過該工具。
- 腳本內仍要再檢查一次平台（`sys.platform`），並以白名單限制能做的事，絕不把模型給的字串直接當指令執行。
- `system_open_app` 只是開啟程式、沒有破壞性，因此 `confirm: false`；會刪檔、關機、送出資料的系統功能必須 `confirm: true`（規則見 SPEC.md §5）。

## 回答風格

- 回答使用者問的那一項就好（例如只問硬碟就只說剩餘空間），完整資訊已在卡片上。
- 開啟程式：「好，已經幫你打開記事本。」（注意：程式開在這台電腦的桌面上，不是平板或手機上。）

## 開發說明

- `JOBS_SYSTEM_DRY_RUN=1`：`system_open_app` 只檢查不實際開啟（測試用）。
