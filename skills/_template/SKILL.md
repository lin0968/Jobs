---
name: my-skill
description: （一兩句話說明這個技能做什麼、使用者說什麼時該用它。模型只看得到這段與工具定義，請寫具體。）
version: 0.1.0
# platforms: [windows, linux, macos]   # 只在特定系統可用時才填；省略代表全部
requires:
  runtimes: [python]
  # env: [MY_API_KEY]                  # 需要的環境變數；缺少時 agent 會停用此技能
tags: [example]
---

# 我的技能（範本）

> 建立新技能：複製 `_template/` 為 `skills/<技能名>/`，把本檔 `name` 改成資料夾名，
> 把 `tools/example.json` 改名為 `<工具名>.json`（檔名 = 工具名，全域唯一、snake_case、建議以技能名開頭），
> 然後執行 `python skills/scripts/validate.py` 與 `python -m pytest skills/<技能名>`。

## 什麼時候用

- 使用者說「……」時。
- 不要在「……」時使用（交給其他技能）。

## 工具

- `my_skill_example(text)`：把文字原樣回傳，並顯示一張 `info` 卡。

## 回答風格

- 一兩句口語化的繁體中文；卡片已經顯示細節時，不要再把數字全部唸一遍。
- 工具回傳 `ok: false` 時，如實告訴使用者失敗原因，不要假裝成功。
