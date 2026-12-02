"""把 dist\\LocalChat 壓成安裝程式內附的 payload.zip（LZMA，比一般 zip 小一半），並寫 meta.json。

用法：python installer\\make_payload.py <程式資料夾> <輸出資料夾>
"""
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for banned in ("models", "data"):
        if (src / banned).exists():
            sys.exit(f"{src / banned} exists - remove it so models and personal data are not packed")
    files = sorted(p for p in src.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    size = 0
    with zipfile.ZipFile(out / "payload.zip", "w", zipfile.ZIP_LZMA) as z:
        for p in files:
            z.write(p, f"LocalChat/{p.relative_to(src).as_posix()}")
            size += p.stat().st_size
    models = sum(f[2] for key in [config.MODEL] for f in config.MODELS[key]["files"])
    models += config.WHISPER_FILE[2] + config.TTS_ARCHIVE[2] + config.KWS_ARCHIVE[2]
    models += config.SPEAKER_FILE[2] + config.VAD_FILE[2]
    meta = {"version": config.APP_VERSION, "size": size, "files": len(files), "models_gb": round(models / 1e9, 1)}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    print(f"payload {len(files)} files, {size / 1e6:.0f} MB -> {(out / 'payload.zip').stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
