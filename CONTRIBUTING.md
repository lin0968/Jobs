# 協作指南

## 分工

四個部分彼此獨立開發，靠兩份契約銜接：

- [docs/protocol.md](docs/protocol.md)：web-ui ⇄ agent ⇄ model-server（唯一來源是 `agent/crates/jobs-protocol`）
- [skills/SPEC.md](skills/SPEC.md)：agent ⇄ 技能

只修改自己負責的部分就不需要協調；**修改契約時**，必須在 PR 中標註受影響的部分，並請對應的負責人審查。

## 分支與 PR

- `main` 隨時保持可建置；功能開發請開分支：`<部分>/<簡述>`，例如 `web-ui/confirm-countdown`、`agent/skill-loader`。
- 一個 PR 只改一個部分（協定變更除外，協定變更要一次同步 agent、protocol/schema、web-ui 型別與文件）。
- PR 必須通過 CI（`.github/workflows/ci.yml`）：Rust fmt/clippy/test（Windows、Linux、macOS）、web-ui typecheck/test/build、model-server pytest、skills validate/pytest。
- Commit 訊息用繁體中文，開頭標註範圍：`agent: …`、`web-ui: …`、`model-server: …`、`skills: …`、`docs: …`。

## 協定變更流程

1. 修改 `agent/crates/jobs-protocol` 的型別（不相容的變更要把 `PROTOCOL_VERSION` 加 1）。
2. `cd agent; cargo run -p jobs-protocol --bin export-schema`，更新 `protocol/schema/`。
3. `cd web-ui; npm run gen:protocol`，再修正 TypeScript 的編譯錯誤。
4. 更新 `docs/protocol.md`。
5. CI 會檢查 `protocol/schema/` 是否與 Rust 型別一致。

## 新增技能

複製 `skills/_template/`，照 [skills/SPEC.md](skills/SPEC.md) 撰寫，執行 `python skills/scripts/validate.py` 與 `pytest skills`。不可逆、對外或批次的工具設定 `confirm: true`；單一、可復原的明確操作不需要（見 SPEC §5）。

## 程式風格

- 文件與註解使用繁體中文，識別字使用英文。
- Rust：`cargo fmt`、`clippy -D warnings`。
- TypeScript：strict mode。
- Python：型別標註、Pydantic 模型，3.11 以上。
- 跨平台：路徑用各語言的路徑 API 組合，不要寫死 `\` 或 `/`；腳本同時提供 PowerShell 與 bash 版本，或用 Python 撰寫。
