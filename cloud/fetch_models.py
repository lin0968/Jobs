"""雲端版：下載缺少的模型（語言模型＋影像模組、語音辨識、朗讀、喚醒詞、聲紋、語音偵測，約 4.2 GB）。

在程式資料夾執行：
  python cloud/fetch_models.py               下載缺少的檔案（已有的略過；中斷後再執行會續傳）
  python cloud/fetch_models.py --check       只檢查不下載；缺檔案時結束碼 1
  python cloud/fetch_models.py --model 0.8b  改用 0.8B 語言模型

模型放在環境變數 LOCALCHAT_MODELS 指定的資料夾（沒設定時是程式資料夾底下的 models/）。
下載、續傳、SHA256 驗證都由 app.downloader 處理。失敗時結束碼不是 0。
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# 用 python cloud/fetch_models.py 執行時，讓 config、app 從程式資料夾載入（而不是 cloud/ 底下）
sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != HERE]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from app import downloader  # noqa: E402
from app.paths import MODELS  # noqa: E402


def human(n: float) -> str:
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


class Progress:
    """給 downloader.fetch 的進度回呼：終端機上同一行更新，寫到紀錄檔時每 10 秒一行。"""

    def __init__(self, item):
        self.item = item
        self.tty = sys.stdout.isatty()
        self.start = time.monotonic()
        self.first = None          # 續傳時一開始就有的位元組，不算進速度
        self.last = 0.0
        self.finished = False

    def __call__(self, done: int):
        complete = done >= self.item.size
        if complete and self.finished:      # 驗證完後最後一次回呼，已經印過了
            return
        self.finished = False               # 驗證失敗重新下載時會再從頭回報
        now = time.monotonic()
        if self.first is None or done < self.first:
            self.first = done
            self.start = now
        if not complete and now - self.last < (0.5 if self.tty else 10):
            return
        self.last = now
        speed = (done - self.first) / max(now - self.start, 1e-6)
        text = f"  {done * 100 / self.item.size:5.1f}%  {human(done)} / {human(self.item.size)}"
        if speed > 0 and not complete:
            text += f"  {speed / 1e6:.1f} MB/s  剩約 {int((self.item.size - done) / speed)} 秒"
        if complete:
            text += "  下載完成，檢查檔案中…"
            self.finished = True
        if self.tty:
            print("\r" + text.ljust(78), end="\n" if complete else "", flush=True)
        else:
            print(text, flush=True)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="下載小賈維斯雲端版需要的模型")
    ap.add_argument("--model", choices=sorted(config.MODELS), help=f"語言模型（預設 {config.MODEL}，見 config.py）")
    ap.add_argument("--check", action="store_true", help="只檢查，不下載；缺檔案時結束碼 1")
    args = ap.parse_args(argv)
    if args.model:
        config.MODEL = args.model

    items = downloader.required()
    missing = [i for i in items if not i.present()]
    if not missing:
        print(f"模型都已就緒（{len(items)} 個，{MODELS}）。")
        return 0

    total = sum(i.size for i in missing)
    print(f"模型資料夾：{MODELS}")
    print(f"缺少 {len(missing)} 個模型，共 {human(total)}：")
    for i in missing:
        print(f"  - {i.label}（{human(i.size)}）")
    if args.check:
        return 1

    free = shutil.disk_usage(MODELS).free
    if free < total * 1.2:
        print(f"注意：磁碟只剩 {human(free)}，可能不夠（需要約 {human(total * 1.2)}）。", flush=True)

    for n, item in enumerate(missing, 1):
        print(f"[{n}/{len(missing)}] 下載 {item.label}（{human(item.size)}）", flush=True)
        try:
            downloader.fetch(item, Progress(item))
        except KeyboardInterrupt:
            print("\n已中斷。下次執行會從中斷處繼續下載。")
            return 130
        except Exception as e:      # downloader 失敗時丟 RuntimeError；其他錯誤（磁碟滿等）也一併回報
            print(f"  失敗：{e}", file=sys.stderr, flush=True)
            return 1
        print("  完成", flush=True)

    still = [i.label for i in items if not i.present()]
    if still:
        print("仍然缺少：" + "、".join(still), file=sys.stderr)
        return 1
    print(f"全部模型下載完成（{MODELS}）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
