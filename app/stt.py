"""語音轉文字：whisper.cpp 的 whisper-server 常駐，錄音送過去辨識。這個檔案不依賴 Qt。"""
import json
import os
import urllib.request
import uuid

import config
from . import proc
from .paths import DATA, ENGINE, MODELS
from .zh import ensure_traditional


class WhisperEngine:
    def __init__(self, log=None, threads=None):
        self.port = 0
        self.proc = None
        self.log = log or DATA / "whisper-server.log"
        self.threads = threads

    def start(self, timeout: float = 120):
        self.port = proc.free_port()
        threads = self.threads or max(1, min(8, (os.cpu_count() or 4) // 2))
        self.proc = proc.spawn([
            str(ENGINE / "whisper" / f"whisper-server{proc.EXE}"),
            "-m", config.WHISPER_FILE[1],                 # 相對於 models/ 的路徑
            "-l", "zh", "-t", str(threads), "-nt", "-sns",
            "--host", "127.0.0.1", "--port", str(self.port),
        ], self.log, cwd=MODELS)
        if not proc.wait_http(f"http://127.0.0.1:{self.port}/", self.proc, timeout):
            proc.stop(self.proc)
            raise RuntimeError("語音辨識啟動失敗：\n" + proc.tail(self.log))

    def stop(self):
        proc.stop(self.proc)
        self.proc = None

    def transcribe(self, wav: bytes, hint: str = "", names: str = "") -> str:
        """送一段 16kHz 單聲道 WAV，回傳繁體中文文字。

        hint：這時候使用者可能會說的指令（例如音樂播放中時的「停止播放、暫停」）。
        放進提示句可以讓短指令辨識得比較準；平常不給，因為會讓人名、歌名比較容易聽錯。
        names：喚醒詞（JOBS 介面的跟續對話中，使用者常會先叫一聲名字；不給的話
        「小賈維斯」常被聽成「效價微思」，實測給了之後 9 次全對、其他句子不受影響）。
        """
        boundary = uuid.uuid4().hex
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n".encode() + wav + b"\r\n",
        ]
        # 提示句用繁體，whisper 就會直接輸出繁體（不給的話常出現「气、么」這類 Big5 也有、轉不掉的簡體字）
        prompt = "以下是繁體中文的句子"
        if names:
            prompt += f"，可能會先叫語音助理的名字「{names}」"
        if hint:
            prompt += f"，可能是對語音助理說的話，例如：{hint}"
        prompt += "。"
        for name, value in (("response_format", "json"), ("temperature", "0.0"), ("prompt", prompt)):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        parts.append(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/inference", data=b"".join(parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            text = json.loads(r.read().decode("utf-8", "replace")).get("text", "")
        text = ensure_traditional(" ".join(text.split()))
        if any("一" <= c <= "鿿" for c in text):      # 中文句子用全形標點
            text = text.translate(str.maketrans({",": "，", "?": "？", "!": "！"}))
        return text
