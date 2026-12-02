"""首次啟動下載：續傳、SHA256 驗證、已存在就跳過。這個檔案不依賴 Qt。"""
import hashlib
import shutil
import tarfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import config
from . import net
from .paths import MODELS


@dataclass
class Item:
    label: str
    url: str
    dest: Path
    size: int
    sha256: str
    extract_to: Path | None = None   # 壓縮檔解開後的資料夾
    check: str = "model.onnx"        # 解開後這個檔案存在就視為已完成
    keep: tuple = ()                 # 只解出檔名含這些字的檔案（空的就全部解出）

    def present(self) -> bool:
        if self.extract_to is not None:
            return (self.extract_to / self.check).exists()
        return self.dest.exists() and self.dest.stat().st_size == self.size


def tts_dir() -> Path:
    return MODELS / "tts" / config.TTS_DIR


def llm_items(model: str) -> list[Item]:
    """本機語言模型 model（config.MODELS 的鍵）需要的檔案。"""
    model = model if model in config.MODELS else config.MODEL
    keys = [model]
    spec = config.MODELS[model]["spec"][0] if config.SPEC_TYPE == "auto" else config.SPEC_TYPE
    if spec == "draft-simple" and config.DRAFT_MODEL not in keys:
        keys.append(config.DRAFT_MODEL)
    items = []
    for key in keys:
        m = config.MODELS[key]
        names = ["語言模型", "影像模組"] if key == model else ["草稿模型", "草稿影像模組"]
        files = m["files"] if key == model else m["files"][:1]
        for (url, rel, size, sha), name in zip(files, names):
            items.append(Item(f"{m['label']} {name}", url, MODELS / rel, size, sha))
    return items


def llm_present(model: str) -> bool:
    return all(i.present() for i in llm_items(model))


def required(model: str | None = None, include_llm: bool = True) -> list[Item]:
    """列出執行所需的全部檔案。include_llm=False：用雲端 API，不需要本機語言模型。"""
    items = llm_items(model or config.MODEL) if include_llm else []
    url, rel, size, sha = config.WHISPER_FILE
    items.append(Item("語音辨識模型", url, MODELS / rel, size, sha))
    url, rel, size, sha = config.TTS_ARCHIVE
    items.append(Item("朗讀語音模型", url, MODELS / rel, size, sha, extract_to=tts_dir()))
    url, rel, size, sha = config.KWS_ARCHIVE
    items.append(Item("喚醒詞模型", url, MODELS / rel, size, sha, extract_to=MODELS / "wake" / config.KWS_DIR,
                      check=f"encoder-{config.KWS_MODEL}.int8.onnx",
                      keep=(f"{config.KWS_MODEL}.int8.onnx", f"decoder-{config.KWS_MODEL}.onnx",
                            "tokens.txt", "en.phone")))
    for label, (url, rel, size, sha) in (("聲紋模型", config.SPEAKER_FILE), ("語音偵測模型", config.VAD_FILE)):
        items.append(Item(label, url, MODELS / rel, size, sha))
    return items


def missing(model: str | None = None, include_llm: bool = True) -> list[Item]:
    return [i for i in required(model, include_llm) if not i.present()]


class Cancelled(Exception):
    pass


def _sha256(path: Path, cancelled) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            if cancelled():
                raise Cancelled()
            h.update(chunk)
    return h.hexdigest()


def fetch(item: Item, progress, cancelled=lambda: False):
    """下載一個檔案。progress(已下載位元組) 會被反覆呼叫。失敗丟出 RuntimeError。"""
    item.dest.parent.mkdir(parents=True, exist_ok=True)
    part = item.dest.with_name(item.dest.name + ".part")
    for attempt in range(4):
        have = part.stat().st_size if part.exists() else 0
        if have > item.size:
            part.unlink()
            have = 0
        if have < item.size:
            req = urllib.request.Request(item.url, headers={"User-Agent": "LocalChat"})
            if have:
                req.add_header("Range", f"bytes={have}-")
            try:
                with net.urlopen(req, timeout=60) as r:
                    if have and r.status != 206:      # 伺服器不支援續傳，從頭來
                        have = 0
                    with open(part, "ab" if have else "wb") as f:
                        while chunk := r.read(1 << 18):
                            if cancelled():
                                raise Cancelled()
                            f.write(chunk)
                            have += len(chunk)
                            progress(have)
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                if attempt == 3:
                    raise RuntimeError(f"{item.label} 下載失敗：{net.explain(e)}") from e
                continue   # 已下載的部分留著，下一輪續傳
        if part.stat().st_size == item.size and (not item.sha256 or _sha256(part, cancelled) == item.sha256):
            break
        part.unlink(missing_ok=True)   # 大小或雜湊不符，整個重來
        if attempt == 3:
            raise RuntimeError(f"{item.label} 驗證失敗，請重新下載。")
    progress(item.size)
    if item.extract_to is None:
        part.replace(item.dest)
        return
    # 壓縮檔：解到暫存資料夾，成功後才換成正式名稱
    tmp = item.extract_to.with_name(item.extract_to.name + ".extracting")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tarfile.open(part, "r:bz2") as tar:
        members = [m for m in tar.getmembers()
                   if not item.keep or (m.isfile() and any(k in Path(m.name).name for k in item.keep))]
        tar.extractall(tmp, members=members, filter="data")
    inner = tmp / item.extract_to.name
    shutil.rmtree(item.extract_to, ignore_errors=True)
    (inner if inner.is_dir() else tmp).replace(item.extract_to)
    shutil.rmtree(tmp, ignore_errors=True)
    part.unlink(missing_ok=True)
