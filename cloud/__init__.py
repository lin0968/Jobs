"""小賈維斯雲端多人版：瀏覽器登入後使用，伺服器上每個帳號跑一份桌面版的流程（不顯示視窗）。

結構：
  main.py      啟動：Qt 事件迴圈（主執行緒）＋ aiohttp 網頁伺服器（背景執行緒）
  server.py    網頁、帳號 API、WebSocket（協定見 PROTOCOL.md）
  accounts.py  帳號與登入（SQLite）
  engines.py   所有帳號共用的模型、語音辨識、朗讀
  session.py   每個帳號一份：沿用 app/jobs/host.py 的 JobsWindow，裝置換成瀏覽器
  devices.py   瀏覽器的麥克風、喇叭、相機（介面與桌面版相同）
  music.py     播放 YouTube 音樂（在使用者的瀏覽器播放）
"""
