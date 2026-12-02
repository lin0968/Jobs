"""llama.cpp 的 llama-server：啟動、Vulkan→CPU 後備、串流對話。這個檔案不依賴 Qt。"""
import http.client
import json
import re
import socket
import subprocess

import config
from . import proc
from .paths import DATA, ENGINE, MODELS


def abort(conn):
    """從別的執行緒中斷正在進行的請求（取消對話、取消報告）。

    holder 裡放的可能是 http.client 連線，也可能是 API 引擎提供、有 abort() 方法的物件。
    """
    try:
        if hasattr(conn, "abort"):
            conn.abort()
        else:
            conn.sock.shutdown(socket.SHUT_RDWR)
    except (OSError, AttributeError, RuntimeError):
        pass


def model_paths(key: str):
    """回傳 (主模型, 影像投影檔) 的完整路徑。"""
    files = config.MODELS[key]["files"]
    return MODELS / files[0][1], MODELS / files[1][1]


BACKEND_NAMES = {"cuda": "CUDA", "vulkan": "Vulkan", "cpu": "CPU", "openai": "OpenAI 相容 API", "claude": "Claude API"}
API_BACKENDS = ("openai", "claude")


def make_engine(settings):
    """依設定的「模型來源」建立引擎（還沒啟動）。三種引擎的 start/stop/chat/ask_json 用法相同。"""
    import os

    from . import secret
    source = settings["llm_source"]
    if source == "openai":
        from .llm_api import OpenAIEngine
        key = secret.get("openai_key") or os.environ.get("OPENAI_API_KEY", "")
        return OpenAIEngine(settings["openai_base"], key, settings["openai_model"])
    if source == "claude":
        from .llm_api import ClaudeEngine
        key = secret.get("claude_key") or os.environ.get("ANTHROPIC_API_KEY", "")
        return ClaudeEngine(key, settings["claude_model"], settings["claude_effort"])
    return LlamaEngine(model=settings["local_model"], backend=settings["backend"])


def server_exe(backend: str):
    return ENGINE / f"llama-{backend}" / f"llama-server{proc.EXE}"


def vulkan_devices() -> list[str]:
    """列出 Vulkan 版看得到的顯示卡；沒有 Vulkan 或程式起不來就回空清單。"""
    exe = server_exe("vulkan")
    if not exe.exists():
        return []
    try:
        out = subprocess.run([str(exe), "--list-devices"], capture_output=True, timeout=30,
                             creationflags=proc.NO_WINDOW).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return []
    names = re.findall(r"^\s*Vulkan\d+:\s*(.+)$", out, re.M)
    return [re.sub(r"\s*\(\d+ MiB.*\)\s*$", "", n).strip() for n in names]   # 去掉後面的記憶體數字


def cuda_devices() -> list[str]:
    """CUDA 版（雲端 Linux）看得到的顯示卡。"""
    exe = server_exe("cuda")
    if not exe.exists():
        return []
    try:
        out = subprocess.run([str(exe), "--list-devices"], capture_output=True, timeout=60,
                             creationflags=proc.NO_WINDOW).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return []
    names = re.findall(r"^\s*CUDA\d+:\s*(.+)$", out, re.M)
    return [re.sub(r"\s*\(\d+ MiB.*\)\s*$", "", n).strip() for n in names]


class LlamaEngine:
    def __init__(self, model=None, spec_type=None, backend=None, n_max=None, draft=None, parallel=1, log=None):
        self.model = model if model in config.MODELS else config.MODEL
        self.label = config.MODELS[self.model]["label"]
        self.spec_type = config.SPEC_TYPE if spec_type is None else spec_type
        self.n_max = n_max or config.SPEC_DRAFT_N_MAX
        self.auto_spec = self.spec_type == "auto"
        if self.auto_spec:
            self.spec_type, self.n_max = config.MODELS[self.model]["spec"]
        self.want_backend = backend or config.BACKEND
        self.draft = draft or config.DRAFT_MODEL
        self.parallel = max(1, int(parallel))   # 同時處理幾段對話（雲端多人版用；桌面版 1）
        self.backend = ""       # 實際用到的："cuda"、"vulkan" 或 "cpu"
        self.device = ""        # 顯示卡名稱（CPU 時為空）
        self.port = 0
        self.proc = None
        self.log = log or DATA / "llama-server.log"

    def _args(self, backend: str) -> list[str]:
        files = config.MODELS[self.model]["files"]      # 相對於 models/ 的路徑
        a = [str(server_exe(backend)),
             "-m", files[0][1], "--mmproj", files[1][1],
             "--host", "127.0.0.1", "--port", str(self.port),
             # 多個平行槽時總長度跟著放大，每段對話仍有 CONTEXT 可用
             "-c", str(config.CONTEXT * self.parallel), "-np", str(self.parallel), "--reasoning", "off"]
        if backend in ("vulkan", "cuda"):
            a += ["-ngl", "all"]
        if self.spec_type and self.spec_type != "none":
            a += ["--spec-type", self.spec_type, "--spec-draft-n-max", str(self.n_max)]
            if self.spec_type == "draft-simple":
                a += ["-md", config.MODELS[self.draft]["files"][0][1]]
                if backend in ("vulkan", "cuda"):
                    a += ["-ngld", "all"]
        return a

    def start(self, timeout: float = 240):
        """啟動伺服器並等模型載入完成。失敗時丟出 RuntimeError。"""
        if self.want_backend == "cpu":
            order = ["cpu"]
        elif self.want_backend == "cuda":
            devices = cuda_devices()
            self.device = devices[0] if devices else ""
            order = ["cuda"] if devices else []
        else:
            cuda = cuda_devices() if self.want_backend == "auto" else []    # 只有雲端版（Linux）有 CUDA 版
            devices = vulkan_devices()
            self.device = (cuda or devices or [""])[0]
            order = (["cuda"] if cuda else []) + (["vulkan"] if devices else []) \
                + ([] if self.want_backend == "vulkan" else ["cpu"])
        if not order:
            raise RuntimeError("找不到可用的顯示卡（CUDA／Vulkan）。")
        for backend in order:
            if self.auto_spec:          # CPU 上投機解碼的效果和顯示卡不同，模型可以另外指定（"spec_cpu"）
                m = config.MODELS[self.model]
                self.spec_type, self.n_max = m.get("spec_cpu", m["spec"]) if backend == "cpu" else m["spec"]
            self.port = proc.free_port()
            self.proc = proc.spawn(self._args(backend), self.log, cwd=MODELS)
            if proc.wait_http(f"http://127.0.0.1:{self.port}/health", self.proc, timeout):
                self.backend = backend
                if backend == "cpu":
                    self.device = ""
                elif backend == "vulkan":
                    self.device = devices[0] if devices else ""
                try:        # 暖機：第一次推論要編譯著色器，先跑掉，使用者的第一句話才不用等
                    list(self.chat([{"role": "user", "content": "你好"}], temperature=0, max_tokens=2))
                except Exception:
                    pass
                return
            proc.stop(self.proc)
        raise RuntimeError("模型伺服器啟動失敗：\n" + proc.tail(self.log))

    def stop(self):
        proc.stop(self.proc)
        self.proc = None

    def ask_json(self, messages: list[dict], schema: dict, max_tokens: int = 80, holder: list | None = None) -> dict:
        """要模型輸出符合 schema 的 JSON（不串流）。給程式內部的小判斷用，例如「要不要上網搜尋」。

        輸出格式由伺服器強制，所以小模型也一定會回合法的 JSON。
        """
        body = json.dumps({
            "messages": messages, "temperature": 0, "max_tokens": max_tokens,
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}},
        }).encode("utf-8")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        if holder is not None:
            holder.append(conn)
        try:
            conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
            resp = conn.getresponse()
            data = resp.read()
            if resp.status != 200:
                raise RuntimeError(f"模型伺服器回應 {resp.status}")
            return json.loads(json.loads(data)["choices"][0]["message"]["content"])
        finally:
            conn.close()

    def chat(self, messages: list[dict], temperature=None, max_tokens=None, holder: list | None = None):
        """串流對話。逐段 yield ("text", 文字)，最後 yield ("done", timings 字典)。

        holder 若給一個 list，會放進連線物件，別的執行緒可以關掉它來中斷生成。
        """
        body = json.dumps({
            "messages": messages, "stream": True,
            "temperature": config.TEMPERATURE if temperature is None else temperature,
            "max_tokens": max_tokens or config.MAX_TOKENS,
        }).encode("utf-8")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        if holder is not None:
            holder.append(conn)
        try:
            conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
            resp = conn.getresponse()
            if resp.status != 200:
                raise RuntimeError(f"模型伺服器回應 {resp.status}：{resp.read(500).decode('utf-8', 'replace')}")
            timings = {}
            for raw in resp:
                line = raw.strip()
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                obj = json.loads(data)
                if obj.get("timings"):
                    timings = obj["timings"]
                for choice in obj.get("choices", []):
                    text = (choice.get("delta") or {}).get("content")
                    if text:
                        yield "text", text
            yield "done", timings
        finally:
            conn.close()
