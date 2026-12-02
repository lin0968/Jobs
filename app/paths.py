"""開發時與打包後共用的路徑：一律以程式所在資料夾為根，整個資料夾可以直接搬走。"""
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent.parent

# 雲端版可以用環境變數把引擎、模型、資料放到別處（例如 RunPod 的 /workspace 永久磁碟）；桌面版不設定，照舊。
ENGINE = Path(os.environ.get("LOCALCHAT_ENGINE") or ROOT / "engine")
MODELS = Path(os.environ.get("LOCALCHAT_MODELS") or ROOT / "models")
DATA = Path(os.environ.get("LOCALCHAT_DATA") or ROOT / "data")

for _d in (MODELS, DATA):
    _d.mkdir(parents=True, exist_ok=True)

_cwd_lock = threading.Lock()


@contextmanager
def inside(folder: Path):
    """sherpa-onnx 開不了含中文的路徑：載入模型時暫時把工作目錄切到模型資料夾，檔名一律用相對路徑。
    工作目錄是整個程式共用的，所以各執行緒輪流使用；模型在建立時就讀進記憶體，之後不再需要這個目錄。"""
    with _cwd_lock:
        old = os.getcwd()
        os.chdir(folder)
        try:
            yield
        finally:
            os.chdir(old)
