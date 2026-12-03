"""播放音樂／影片：給「原本的對話視窗」用。Ssun JOBS 介面不用這個檔案，改用程式內建的 app/jobs/music.py
（在 JOBS 畫面裡用內嵌播放器播放，可以用說的暫停、繼續、停止）。

不需要外部腳本或另外裝 Python：用程式內建的搜尋（app/media.py）找到影片，用預設瀏覽器開啟播放。
瀏覽器裡的播放程式控制不到，所以停止、暫停要請使用者自己在瀏覽器操作。
"""
import webbrowser

from app import media
from app.jobs.music import candidates


def available(settings):
    return None             # 搜尋是內建的，不需要外部程式


def run(arguments: dict, settings: dict) -> str:
    mode = str(arguments.get("mode") or "").strip()
    query = str(arguments.get("query") or "").strip()
    if mode in ("stop", "pause", "resume"):
        return "原本的對話視窗是用瀏覽器播放，請直接在瀏覽器暫停或關掉那個分頁（Ssun JOBS 介面可以用說的控制）。"
    if mode not in ("song", "artist") or not query:
        return "沒有說要播放哪首歌或哪位歌手。"
    try:
        picks = candidates(media.search_youtube(query, 10))
    except Exception as e:
        return f"搜尋 YouTube 失敗（{e}），可能是沒有網路。"
    if not picks:
        return f"在 YouTube 找不到「{query}」。"
    webbrowser.open(picks[0]["page"])
    return f"已用瀏覽器開啟：{picks[0]['title']}"
