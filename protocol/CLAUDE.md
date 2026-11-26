# protocol — 共用通訊協定

先讀根目錄 `CLAUDE.md`。修改流程與訊息一覽見 `README.md`。

## 規則

- `src/jarvis_protocol/models.py`（前端 ↔ core）與 `hardware.py`（core → hardware）是唯一來源
- 改完必須重新產生：`..\core\.venv\Scripts\python -m jarvis_protocol.export_schema` → `npm run gen:ts` → `npm run check`
- `schema/`、`ts/` 為自動產生，不要手動改
- 不相容變更要把 `PROTOCOL_VERSION` 加 1，並同步更新 `web-shared/src/useJarvis.ts` 的 `PROTOCOL_VERSION`
- 本套件被 core、hardware（Python, editable install）與 web-shared / face-app / body-app（npm workspace）共用：改動後要跑所有使用者的測試/型別檢查

## 待辦

- [ ] 音訊/影像串流訊息（WebSocket 二進位 或 WebRTC 信令，待決定）
- [ ] TTS 音訊下發給前端的訊息
- [ ] body-app 面板資料（天氣、行事曆、通知…）的訊息格式
- [ ] `ts/index.d.ts` 補上 hardware 型別（若前端需要）
