"""使用者檔案：最多五位，各自有名稱、資訊、喚醒詞與聲紋，存在 data/profiles.json（聲紋只有數字特徵，沒有錄音）。

誰說的：聽到喚醒詞後，在用這個喚醒詞的使用者裡比對聲紋，最像且超過門檻的就是他；
沒錄聲紋的使用者則是任何人說他的喚醒詞都算。
"""
import json
import time

import numpy as np

import config
from .paths import DATA

SLOTS = 5


def _blank() -> dict:
    return {"enabled": False, "name": "", "info": "", "wake_words": "", "voiceprint": None}


def _load(path):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


class Profiles:
    def __init__(self, settings=None, folder=None):
        self.folder = folder or DATA            # 雲端版：每個帳號自己的資料夾
        self.path = self.folder / "profiles.json"
        data = _load(self.path)
        items = data.get("profiles") if isinstance(data, dict) else None
        migrated = not items
        if migrated:
            items = self._initial(settings, self.folder)
        self.items = [{**_blank(), **(p if isinstance(p, dict) else {})} for p in items[:SLOTS]]
        self.items += [_blank() for _ in range(SLOTS - len(self.items))]
        if migrated:
            self.save()
            old = self.folder / "voiceprint.json"
            if self.items[0]["voiceprint"] is not None and old.exists():
                old.unlink()        # 已搬進 profiles.json；不留第二份聲紋

    @staticmethod
    def _initial(settings, folder) -> list:
        """第一次使用：第 1 位沿用舊版的喚醒詞與聲紋（data/voiceprint.json）。"""
        first = _blank()
        first["enabled"] = True
        first["wake_words"] = (settings.values.get("wake_words") if settings else None) or config.WAKE_WORD
        old = _load(folder / "voiceprint.json")
        if isinstance(old, dict) and old.get("mean"):
            first["voiceprint"] = old
        return [first]

    def save(self):
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"version": 1, "profiles": self.items}, ensure_ascii=False), "utf-8")
        tmp.replace(self.path)

    def update(self, slot: int, **fields):
        self.items[slot].update(fields)
        self.save()

    def clear(self, slot: int):
        self.items[slot] = _blank()
        self.save()

    # ── 顯示 ────────────────────────────────────────────────────────
    def label(self, slot: int) -> str:
        return self.items[slot]["name"].strip() or f"使用者 {slot + 1}"

    def summary(self, slot: int) -> str:
        p = self.items[slot]
        if not (p["enabled"] or p["name"] or p["wake_words"]):
            return f"{slot + 1}.　（未使用）"
        state = "" if p["enabled"] else "（停用）"
        voice = "已錄聲紋" if self.voice(slot) is not None else "未錄聲紋"
        words = f"「{p['wake_words']}」" if p["wake_words"] else "（沒有喚醒詞）"
        return f"{slot + 1}.　{self.label(slot)}{state}　{words}　{voice}"

    # ── 聲紋 ────────────────────────────────────────────────────────
    def voice(self, slot: int):
        """這位使用者的聲紋（平均特徵向量）；沒錄、或換過聲紋模型時回傳 None。"""
        vp = self.items[slot]["voiceprint"]
        if not vp or vp.get("model") != config.SPEAKER_FILE[1]:
            return None
        return np.asarray(vp["mean"], np.float32)

    def describe_voice(self, slot: int) -> str:
        vp = self.items[slot]["voiceprint"]
        if self.voice(slot) is None:
            return "尚未錄製（任何人說這位使用者的喚醒詞都會觸發）"
        return f"已錄製（{vp['created']}，說「{vp['phrase']}」{len(vp['embeddings'])} 次）"

    def set_voice(self, slot: int, embeddings: list, phrase: str):
        mean = np.mean(embeddings, axis=0)
        mean /= np.linalg.norm(mean)
        self.update(slot, voiceprint={
            "model": config.SPEAKER_FILE[1], "phrase": phrase, "created": time.strftime("%Y-%m-%d %H:%M"),
            "mean": [round(float(x), 6) for x in mean],
            "embeddings": [[round(float(x), 6) for x in e] for e in embeddings],
        })

    def clear_voice(self, slot: int):
        self.update(slot, voiceprint=None)

    # ── 給模型的說明 ────────────────────────────────────────────────
    def prompt(self, slot: int) -> str:
        """喚醒時附在系統提示詞後面：現在說話的是誰、他的資訊。"""
        p = self.items[slot]
        name, info = p["name"].strip(), p["info"].strip()
        if not name and not info:
            return ""
        who = f"「{name}」" if name else "一位已登記的使用者"
        text = f"\n\n現在對你說話的是{who}。"
        if info:
            text += f"關於{name or '這位使用者'}：{info}"
        if name:
            text += ("\n對話中使用者訊息開頭的「名字：」代表是誰說的（可能有不同的人輪流說話）。"
                     "可以自然地稱呼對方，但不要每句都叫名字。")
        return text
