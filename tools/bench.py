"""實測投機解碼：同一批題目、溫度 0，比較各模式的生成速度與草稿接受率。

用法：.venv\\Scripts\\python.exe tools\\bench.py [vulkan|cpu] [0.8b|2b|4b ...] [--quick]
--quick：只比「關閉」和 draft-mtp 預測 1 個
"""
import base64
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from app.engine import LlamaEngine, model_paths  # noqa: E402

# 讀提示的速度（每輪對話都要先讀系統提示、記憶、歷史；CPU 上這段常比生成還久）
LONG = "以下是使用者要你記住的事：" + "；".join(f"第{i}件事是關於家裡第{i}個房間的擺設與打掃時間" for i in range(60))

PROMPTS = [
    "用三句話介紹台灣的夜市文化。",
    "請說明為什麼天空是藍色的。",
    "給我一個簡單的番茄炒蛋做法。",
    "Explain in a short paragraph what speculative decoding is.",
]
SYSTEM = "你是離線語音助理，使用繁體中文簡短回答。"


def tiny_png() -> str:
    """產生一張 64x64 的紅色 PNG（測試影像輸入用）。"""
    row = b"\x00" + b"\xff\x00\x00" * 64
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(row * 64)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def run(model, spec, backend, n_max=3):
    name = f"{model:5} {spec:13} n={n_max}"
    eng = LlamaEngine(model=model, spec_type=spec, backend=backend, n_max=n_max)
    t0 = time.monotonic()
    try:
        eng.start()
    except RuntimeError as e:
        print(f"{name}  啟動失敗：{str(e)[-300:]}")
        return
    load = time.monotonic() - t0
    try:
        list(eng.chat([{"role": "user", "content": "嗨"}], temperature=0, max_tokens=8))  # 暖機
        tps, drafted, accepted, sample = [], 0, 0, ""
        for p in PROMPTS:
            text = ""
            for kind, val in eng.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": p}],
                                      temperature=0, max_tokens=160):
                if kind == "text":
                    text += val
                else:
                    tps.append(val.get("predicted_per_second", 0))
                    drafted += val.get("draft_n", 0)
                    accepted += val.get("draft_n_accepted", 0)
            sample = sample or text
        pp, pn = 0.0, 0
        for kind, val in eng.chat([{"role": "system", "content": SYSTEM + LONG + str(time.time())},
                                   {"role": "user", "content": "好"}], temperature=0, max_tokens=1):
            if kind == "done":
                pp, pn = val.get("prompt_per_second", 0), val.get("prompt_n", 0)
        img = "—"
        try:
            out = "".join(v for k, v in eng.chat([{"role": "user", "content": [
                {"type": "text", "text": "這張圖是什麼顏色？只回答顏色。"},
                {"type": "image_url", "image_url": {"url": tiny_png()}}]}], temperature=0, max_tokens=20)
                if k == "text")
            img = out.strip().replace("\n", " ")[:20]
        except Exception as e:
            img = f"失敗 {str(e)[:60]}"
        acc = f"{100 * accepted / drafted:.0f}%" if drafted else "—"
        print(f"{name}  {eng.backend:6}  {sum(tps) / len(tps):6.1f} tok/s  接受率 {acc:>4}  "
              f"讀提示 {pp:6.1f} tok/s（{pn} tok）  載入 {load:4.1f}s  影像：{img}", flush=True)
        print(f"      範例：{sample.strip()[:70]!r}")
    finally:
        eng.stop()


if __name__ == "__main__":
    args = sys.argv[1:]
    backend = args[0] if args and args[0] in ("vulkan", "cpu") else "vulkan"
    models = [a for a in args if a in config.MODELS] or config.LOCAL_ORDER
    quick = "--quick" in args
    for m in models:
        if not model_paths(m)[0].exists():
            print(f"{m}: 模型檔還沒下載，略過")
            continue
        run(m, "none", backend)
        for n in ((1,) if quick else (1, 2, 3)):
            run(m, "draft-mtp", backend, n)
        if m == "4b" and backend != "cpu" and not quick and model_paths("0.8b")[0].exists():
            run(m, "draft-simple", backend, 3)
