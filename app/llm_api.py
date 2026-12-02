"""雲端（或其他伺服器）的語言模型：OpenAI 相容 API 與 Claude API。

兩個類別的用法和 engine.LlamaEngine 一樣（start / stop / chat / ask_json，holder 可以中斷），
主程式不用管後面接的是哪一種。這個檔案不依賴 Qt。

- OpenAIEngine：只用標準函式庫（http.client），HTTPS 與本機 HTTP 伺服器（LM Studio、vLLM、llama-server…）都能用。
  各家伺服器支援的參數不太一樣，被拒絕（HTTP 400）時會自動換一種寫法重送，並記住這次程式執行期間有效的寫法。
- ClaudeEngine：用官方 anthropic 套件。這個套件載入要兩三秒，所以第一次真的用到才 import，不拖慢程式啟動。
"""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request

import config
from . import net

CANCELLED = "已取消"
REFUSAL_TEXT = "抱歉，這個問題我沒辦法回答。"


# ── 共用：JSON 處理 ─────────────────────────────────────────────────

def first_json(text: str) -> dict:
    """取出回覆裡第一個 JSON 物件。模型有時會加說明文字或 ```json 區塊。找不到時丟 ValueError。"""
    text = (text or "").strip()
    try:
        value = json.loads(text)
        if isinstance(value, dict):
            return value
    except ValueError:
        pass
    decoder = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("回覆裡沒有 JSON 物件")


def _is_type(value, name) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (isinstance(value, float) and value.is_integer())
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "null":
        return value is None
    return True


def conform(value, schema):
    """檢查 value 是否符合 schema（程式用到的那部分：type、required、properties、enum、const、anyOf、items）。

    回傳整理過的值：enum 只差大小寫時改成 schema 裡的寫法，additionalProperties 為 false 時丟掉多出來的欄位。
    不符合時丟 ValueError。minItems 之類的數量限制不檢查（呼叫端自己會處理）。
    """
    if not isinstance(schema, dict):
        return value
    if "anyOf" in schema or "oneOf" in schema:
        for sub in schema.get("anyOf") or schema.get("oneOf"):
            try:
                return conform(value, sub)
            except ValueError:
                pass
        raise ValueError("不符合任何一種格式")
    if "const" in schema:
        options = [schema["const"]]
    else:
        options = schema.get("enum")
    if options is not None:
        for option in options:
            if value == option and type(value) is type(option):
                return option
        if isinstance(value, str):
            for option in options:
                if isinstance(option, str) and option.lower() == value.lower():
                    return option
        raise ValueError(f"{value!r} 不在可選的值裡")
    kind = schema.get("type")
    kinds = kind if isinstance(kind, list) else [kind] if kind else []
    if kinds and not any(_is_type(value, k) for k in kinds):
        raise ValueError(f"{value!r} 不是 {kind}")
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        missing = [k for k in schema.get("required") or [] if k not in value]
        if missing:
            raise ValueError(f"缺少欄位 {missing}")
        out = {}
        for k, v in value.items():
            if k in props:
                out[k] = conform(v, props[k])
            elif schema.get("additionalProperties") is not False:
                out[k] = v
        return out
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [conform(v, schema["items"]) for v in value]
    if "integer" in kinds and isinstance(value, float):
        return int(value)
    return value


def _schema_note(schema: dict) -> str:
    return ("\n\n只輸出一個符合下面 JSON Schema 的 JSON 物件，不要輸出任何其他文字或 Markdown：\n"
            + json.dumps(schema, ensure_ascii=False))


def _with_system_note(messages: list[dict], note: str) -> list[dict]:
    """把說明加到第一則系統訊息後面（沒有的話新增一則放最前面）。原本的清單不動。"""
    if messages and messages[0].get("role") == "system" and isinstance(messages[0].get("content"), str):
        return [dict(messages[0], content=messages[0]["content"] + note)] + list(messages[1:])
    return [{"role": "system", "content": note.strip()}] + list(messages)


# ── OpenAI 相容 API ─────────────────────────────────────────────────

class _HttpCall:
    """放進 holder 的物件：別的執行緒呼叫 abort() 就中斷這次請求（對連線的 socket 做 shutdown）。

    記住的是 socket 本身而不是 HTTPConnection：回應是 Connection: close 時，http.client 會把 conn.sock 設成 None，
    但回應還在用同一個 socket 讀資料。
    """

    def __init__(self):
        self.aborted = False
        self._sock = None
        self._lock = threading.Lock()

    def attach(self, sock):
        with self._lock:
            self._sock = sock
            if self.aborted:
                _shutdown(sock)

    def detach(self):
        """連線要放回連線池前先放開，之後再呼叫 abort() 才不會關到別人正在用的連線。"""
        with self._lock:
            self._sock = None

    def abort(self):
        with self._lock:
            self.aborted = True
            if self._sock is not None:
                _shutdown(self._sock)

    def check(self):
        if self.aborted:
            raise RuntimeError(CANCELLED)


def _shutdown(sock):
    try:          # 直接對底層 socket 做 shutdown（SSLSocket.shutdown 會先拆掉 TLS 物件，另一個執行緒正在讀時不安全）
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except (OSError, TypeError):
        pass


class _HttpError(Exception):
    def __init__(self, status: int, body: bytes):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.text = body.decode("utf-8", "replace")
        self.message, self.param, self.code = self.text.strip()[:400], "", ""
        try:
            err = json.loads(self.text)
            err = err.get("error", err) if isinstance(err, dict) else err
            if isinstance(err, dict):
                self.message = str(err.get("message") or err.get("detail") or self.message)
                self.param = str(err.get("param") or "")
                self.code = str(err.get("code") or err.get("type") or "")
            elif isinstance(err, str):
                self.message = err
        except ValueError:
            pass


def _is_local(host: str) -> bool:
    if host in ("localhost",) or host.endswith((".localhost", ".local", ".lan")):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return "." not in host


def _https_proxy(host: str):
    """系統或環境變數設定的 HTTPS 代理伺服器 (主機, 埠)。本機與區網位址不走代理。"""
    if _is_local(host):
        return None
    try:
        proxy = urllib.request.getproxies().get("https")
        if not proxy or urllib.request.proxy_bypass(host):
            return None
    except Exception:
        return None
    p = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
    if p.scheme != "http" or not p.hostname:
        return None
    return p.hostname, p.port or 80


class OpenAIEngine:
    """OpenAI 相容的 Chat Completions API（OpenAI、OpenRouter、Groq、LM Studio、vLLM、llama-server…）。"""

    backend = "openai"
    device = ""
    spec_type = "none"
    n_max = 0
    POOL_IDLE = 30          # 閒置超過這麼多秒的連線不再沿用（伺服器可能已經關了）
    CONNECT_TIMEOUT = 15    # 建立連線最多等幾秒（之後讀取回應用各請求自己的逾時）
    REASONING_HEADROOM = 4000

    def __init__(self, base_url: str, api_key: str = "", model: str = ""):
        self.base_url = (base_url or "").strip()
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.models: list[str] = []          # start() 從伺服器讀到的模型清單（有的話）
        parts = urllib.parse.urlsplit(self.base_url)
        self._scheme = parts.scheme.lower()
        self._host = parts.hostname or ""
        self._port = parts.port or (443 if self._scheme == "https" else 80)
        self._path = parts.path.rstrip("/")
        self._query = parts.query
        self._proxy = _https_proxy(self._host) if self._scheme == "https" and self._host else None
        self._windows_ca = False             # 憑證驗證失敗過一次就改用 Python 原本的憑證設定（見 net.py）
        # 這台伺服器接受的寫法；被 400 拒絕時改寫法重送，成功後記住
        self._quirks = {"max_key": "max_tokens", "temperature": True, "stream_options": True, "json": "json_schema"}
        self._idle: list[tuple[http.client.HTTPConnection, float]] = []
        self._pool_lock = threading.Lock()

    @property
    def label(self) -> str:
        return f"API（{self.model or '未指定模型'}）"

    # ── 連線 ──
    def _new_conn(self, timeout: float):
        if self._scheme == "https":
            ctx = net.context(windows_ca=self._windows_ca)
            if self._proxy:
                conn = http.client.HTTPSConnection(*self._proxy, timeout=timeout, context=ctx)
                conn.set_tunnel(self._host, self._port)
                return conn
            return http.client.HTTPSConnection(self._host, self._port, timeout=timeout, context=ctx)
        return http.client.HTTPConnection(self._host, self._port, timeout=timeout)

    def _take(self, timeout: float):
        """拿一條連線：先用連線池裡還新的，沒有就開新的。回傳 (連線, 是不是沿用的)。"""
        now = time.monotonic()
        with self._pool_lock:
            while self._idle:
                conn, since = self._idle.pop()
                if now - since < self.POOL_IDLE and conn.sock is not None:
                    conn.sock.settimeout(timeout)
                    return conn, True
                conn.close()
        return self._new_conn(min(timeout, self.CONNECT_TIMEOUT)), False

    def _give_back(self, conn, resp, call: _HttpCall):
        call.detach()
        if resp.will_close or not resp.isclosed() or call.aborted:
            conn.close()
            return
        with self._pool_lock:
            if len(self._idle) < 4:
                self._idle.append((conn, time.monotonic()))
                return
        conn.close()

    def _headers(self, stream: bool) -> dict:
        h = {"Content-Type": "application/json", "Accept": "text/event-stream" if stream else "application/json",
             "User-Agent": "LocalChat"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _request(self, method: str, path: str, body: dict | None, call: _HttpCall, timeout: float):
        """送出請求，回傳 (連線, 回應)。狀態碼不是 200 時丟 _HttpError；連線問題丟 OSError 類的例外。"""
        if self._scheme not in ("http", "https") or not self._host:
            raise RuntimeError(f"API 網址格式錯誤：「{self.base_url}」（要像 https://api.openai.com/v1）")
        target = self._path + path + (f"?{self._query}" if self._query else "")
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        stream = bool(body and body.get("stream"))
        for attempt in range(3):
            call.check()
            conn, reused = self._take(timeout)
            try:
                if conn.sock is None:
                    conn.connect()
                    conn.sock.settimeout(timeout)
                call.attach(conn.sock)
                call.check()
                conn.request(method, target, body=data, headers=self._headers(stream))
                resp = conn.getresponse()
            except ssl.SSLCertVerificationError:
                call.detach()
                conn.close()
                if self._windows_ca or call.aborted:
                    raise
                self._windows_ca = True          # 換另一種憑證設定再試一次
                continue
            except (http.client.RemoteDisconnected, http.client.BadStatusLine,
                    ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                call.detach()
                conn.close()
                if reused and not call.aborted:  # 沿用的連線已經被伺服器關掉：開新連線重送
                    continue
                raise
            except BaseException:
                call.detach()
                conn.close()
                raise
            if resp.status != 200:
                err = _HttpError(resp.status, resp.read(20000))
                call.detach()
                conn.close()
                raise err
            return conn, resp
        raise ConnectionError("連線一直被中斷")

    # ── 錯誤訊息 ──
    def _error(self, e: Exception, call: _HttpCall) -> RuntimeError:
        if call.aborted:
            return RuntimeError(CANCELLED)
        if isinstance(e, RuntimeError):
            return e
        if isinstance(e, _HttpError):
            msg = e.message
            low = (msg + " " + e.code).lower()
            if e.status == 401:
                return RuntimeError("API 金鑰錯誤或已失效" + (f"（{msg[:120]}）" if msg else ""))
            if e.status == 403:
                return RuntimeError("這個 API 金鑰沒有使用權限" + (f"：{msg[:200]}" if msg else ""))
            if e.status == 404:
                if "model" in low:
                    return RuntimeError(f"找不到模型 {self.model}" + (f"（{msg[:200]}）" if msg else ""))
                return RuntimeError(f"API 網址可能有誤（伺服器回應 404）：{self.base_url}")
            if e.status == 402 or (e.status == 429 and any(w in low for w in ("quota", "billing", "credit", "balance"))):
                return RuntimeError("API 額度已用完或帳戶需要儲值" + (f"：{msg[:200]}" if msg else ""))
            if e.status == 429:
                return RuntimeError("API 請求太頻繁，請稍後再試" + (f"（{msg[:120]}）" if msg else ""))
            if e.status >= 500:
                return RuntimeError(f"API 伺服器忙碌或發生錯誤（HTTP {e.status}），請稍後再試")
            return RuntimeError(f"API 拒絕這個請求（HTTP {e.status}）：{msg[:300]}")
        if isinstance(e, (TimeoutError, socket.timeout)):
            return RuntimeError("API 伺服器沒有回應（逾時）")
        if isinstance(e, ConnectionRefusedError):
            return RuntimeError(f"連不上 API 伺服器：{self._host}:{self._port} 拒絕連線（伺服器有啟動嗎？）")
        if isinstance(e, socket.gaierror):
            return RuntimeError(f"連不上 API 伺服器：找不到主機 {self._host}（請檢查網址和網路）")
        if isinstance(e, ssl.SSLError):
            return RuntimeError("連不上 API 伺服器：" + net.explain(e))
        if isinstance(e, (OSError, http.client.HTTPException)):
            return RuntimeError(f"連不上 API 伺服器：{e or type(e).__name__}")
        if isinstance(e, ValueError):
            return RuntimeError("API 伺服器的回應格式看不懂")
        return RuntimeError(str(e) or type(e).__name__)

    @staticmethod
    def _adapt(e: _HttpError, quirks: dict, body: dict) -> bool:
        """伺服器說不支援某個參數（HTTP 400）時調整 quirks；有調整就回 True（呼叫端重送）。"""
        if e.status not in (400, 422):
            return False
        msg, param = e.message.lower(), e.param.lower()

        def about(key):
            return key in param or key in msg

        if quirks["max_key"] == "max_tokens" and "max_tokens" in body and about("max_tokens") \
                and ("max_completion_tokens" in msg or param == "max_tokens"):
            quirks["max_key"] = "max_completion_tokens"
            return True
        if quirks["temperature"] and "temperature" in body and about("temperature"):
            quirks["temperature"] = False
            return True
        if quirks["stream_options"] and "stream_options" in body and about("stream_options"):
            quirks["stream_options"] = False
            return True
        if "response_format" in body and any(about(k) for k in ("response_format", "json_schema", "json_object")):
            quirks["json"] = {"json_schema": "json_object", "json_object": "none"}.get(quirks["json"], "none")
            return True
        return False

    def _body(self, messages, quirks: dict, temperature, max_tokens: int, stream: bool) -> dict:
        if quirks["max_key"] == "max_completion_tokens":
            # 只收 max_completion_tokens 的是 OpenAI 的推理模型：額度也包含看不到的思考，另外加上思考的空間
            max_tokens += self.REASONING_HEADROOM
        body = {"model": self.model, "messages": messages, "stream": stream, quirks["max_key"]: max_tokens}
        if quirks["temperature"] and temperature is not None:
            body["temperature"] = temperature
        if stream and quirks["stream_options"]:
            body["stream_options"] = {"include_usage": True}
        return body

    def _remember(self, before: dict, after: dict):
        """請求成功後記住這次改過的寫法（只寫入有改的項目，不蓋掉別的執行緒同時學到的）。"""
        for k, v in after.items():
            if v != before[k]:
                self._quirks[k] = v

    # ── 介面 ──
    def start(self, timeout: float = 60):
        """檢查網址、金鑰和連線（GET /models，不花費用）。失敗時丟出 RuntimeError（中文說明）。"""
        if not self.base_url:
            raise RuntimeError("沒有填 API 網址")
        call = _HttpCall()
        try:
            conn, resp = self._request("GET", "/models", None, call, timeout=min(timeout, 30))
            data = resp.read()
            self._give_back(conn, resp, call)
        except _HttpError as e:
            if e.status in (404, 405):       # 有的伺服器沒有 /models
                data = b""
            else:
                raise self._error(e, call) from None
        except (OSError, http.client.HTTPException) as e:
            raise self._error(e, call) from None
        try:
            listed = json.loads(data).get("data") or [] if data else []
            self.models = [str(m.get("id")) for m in listed if isinstance(m, dict) and m.get("id")]
        except (ValueError, AttributeError):
            self.models = []
        if not self.model:
            if not self.models:
                raise RuntimeError("沒有填模型名稱")
            self.model = self.models[0]      # 本機伺服器通常只載入一個模型

    def stop(self):
        with self._pool_lock:
            idle, self._idle = self._idle, []
        for conn, _ in idle:
            conn.close()

    def chat(self, messages: list[dict], temperature=None, max_tokens=None, holder: list | None = None):
        """串流對話。逐段 yield ("text", 文字)，最後 yield ("done", 統計)。"""
        call = _HttpCall()
        if holder is not None:
            holder.append(call)
        temperature = config.TEMPERATURE if temperature is None else temperature
        want = max_tokens or config.MAX_TOKENS
        before = dict(self._quirks)
        quirks = dict(before)
        for _ in range(6):
            body = self._body(messages, quirks, temperature, want, stream=True)
            try:
                conn, resp = self._request("POST", "/chat/completions", body, call, timeout=300)
                break
            except _HttpError as e:
                if self._adapt(e, quirks, body):
                    continue
                raise self._error(e, call) from None
            except (OSError, http.client.HTTPException) as e:
                raise self._error(e, call) from None
        else:
            raise RuntimeError("API 伺服器一直拒絕這個請求")
        self._remember(before, quirks)
        try:
            stats, usage, first = {}, None, None
            for raw in resp:
                line = raw.strip()
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except ValueError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if obj.get("error"):
                    err = obj["error"]
                    raise RuntimeError("API 伺服器回報錯誤：" + str(err.get("message") if isinstance(err, dict) else err)[:300])
                if obj.get("timings"):
                    stats = obj["timings"]       # llama.cpp 系列伺服器會給完整統計
                if obj.get("usage"):
                    usage = obj["usage"]
                for choice in obj.get("choices") or []:
                    text = (choice.get("delta") or {}).get("content")
                    if text:
                        if first is None:
                            first = time.perf_counter()
                        yield "text", text
            call.check()
            if not stats and usage and usage.get("completion_tokens"):
                n = int(usage["completion_tokens"])
                stats = {"predicted_n": n}
                elapsed = time.perf_counter() - first if first else 0
                if elapsed > 0:
                    stats["predicted_per_second"] = n / elapsed
            yield "done", stats
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise self._error(e, call) from None
        finally:
            call.detach()
            conn.close()

    def ask_json(self, messages: list[dict], schema: dict, max_tokens: int = 80, holder: list | None = None) -> dict:
        """要模型輸出符合 schema 的 JSON（不串流），回傳 dict。伺服器不支援 json_schema 時改用提示詞要求。"""
        call = _HttpCall()
        if holder is not None:
            holder.append(call)
        before = dict(self._quirks)
        quirks = dict(before)
        budget, grown = max_tokens, False
        for _ in range(8):
            mode = quirks["json"]
            asked = messages if mode == "json_schema" else _with_system_note(messages, _schema_note(schema))
            body = self._body(asked, quirks, 0, budget, stream=False)
            if mode == "json_schema":
                body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
            elif mode == "json_object":
                body["response_format"] = {"type": "json_object"}
            try:
                conn, resp = self._request("POST", "/chat/completions", body, call, timeout=120)
                data = resp.read()
                self._give_back(conn, resp, call)
            except _HttpError as e:
                if self._adapt(e, quirks, body):
                    continue
                raise self._error(e, call) from None
            except (OSError, http.client.HTTPException) as e:
                raise self._error(e, call) from None
            self._remember(before, quirks)
            try:
                choice = json.loads(data)["choices"][0]
                content = (choice.get("message") or {}).get("content") or ""
                finish = choice.get("finish_reason")
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                raise RuntimeError("API 伺服器的回應格式看不懂") from None
            try:
                return conform(first_json(content), schema)
            except ValueError:
                # 推理型模型的思考也算在 max_tokens 裡：被截斷或空白時給多一點額度再試一次
                if not grown and (finish == "length" or not content.strip()):
                    grown, budget = True, max(budget * 4, budget + 2048)
                    continue
                raise RuntimeError("模型沒有回覆符合格式的 JSON") from None
        raise RuntimeError("API 伺服器一直拒絕這個請求")


# ── Claude API ─────────────────────────────────────────────────────

_anthropic = None


def _sdk():
    """第一次用到才載入 anthropic 套件（要兩三秒）。"""
    global _anthropic
    if _anthropic is None:
        try:
            import anthropic
        except ImportError:
            raise RuntimeError("缺少 anthropic 套件，無法使用 Claude API") from None
        _anthropic = anthropic
    return _anthropic


# 這些模型預設開啟「伺服器端備援」：安全分類器誤擋時，API 會在同一個請求裡改用別的模型回答
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1",
                   "claude-mythos-5-2", "claude-mythos-5-1"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# 舊模型不支援 adaptive thinking（Claude 3、Haiku 4.5、Sonnet 4／4.5、Opus 4／4.1／4.5）
_NO_ADAPTIVE = re.compile(r"claude-(3|haiku-4-5|sonnet-4-[025]|opus-4-[0125])")
# 思考也算在 max_tokens 裡：呼叫端給的是「可見文字」的額度，另外加上思考的空間
THINKING_HEADROOM = 8000
EFFORTS = ("low", "medium", "high", "xhigh", "max")


class _ClaudeCall:
    """放進 holder 的物件：別的執行緒呼叫 abort() 就中斷這次串流（對底層 socket 做 shutdown）。"""

    def __init__(self):
        self.aborted = False
        self._stream = None
        self._lock = threading.Lock()

    def attach(self, stream):
        with self._lock:
            self._stream = stream
            if self.aborted:
                self._kill(stream)

    def detach(self):
        """串流結束、連線要還給連線池前放開，之後再 abort() 才不會關到別人的連線。"""
        with self._lock:
            self._stream = None

    def abort(self):
        with self._lock:
            self.aborted = True
            if self._stream is not None:
                self._kill(self._stream)

    @staticmethod
    def _kill(stream):
        try:
            sock = stream.response.extensions["network_stream"].get_extra_info("socket")
            socket.socket.shutdown(sock, socket.SHUT_RDWR)
            return
        except Exception:
            pass
        try:
            stream.response.close()
        except Exception:
            pass


def _plain_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return str(content or "")


_DATA_URL = re.compile(r"^data:(image/[\w.+-]+);base64,(.*)$", re.S)


def _claude_blocks(content) -> list[dict]:
    """OpenAI 格式的 content（字串或 parts）→ Claude 的 content blocks。空白文字會略過（API 不收）。"""
    if not isinstance(content, list):
        text = content if isinstance(content, str) else str(content or "")
        return [{"type": "text", "text": text}] if text.strip() else []
    images, texts = [], []
    for part in content:
        if not isinstance(part, dict):
            continue
        kind = part.get("type")
        if kind == "text" and str(part.get("text", "")).strip():
            texts.append({"type": "text", "text": str(part["text"])})
        elif kind == "image_url":
            url = part.get("image_url")
            url = url.get("url", "") if isinstance(url, dict) else str(url or "")
            m = _DATA_URL.match(url)
            if m:
                media = "image/jpeg" if m.group(1) == "image/jpg" else m.group(1)
                images.append({"type": "image", "source": {"type": "base64", "media_type": media,
                                                           "data": re.sub(r"\s+", "", m.group(2))}})
            elif url.startswith(("http://", "https://")):
                images.append({"type": "image", "source": {"type": "url", "url": url}})
        elif kind in ("image", "document"):
            images.append(part)              # 已經是 Claude 的格式
    return images + texts                    # 圖片放在文字前面效果較好


def claude_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    """OpenAI 格式的對話 → (system, Claude messages)。

    系統訊息合併成最上層的 system；連續同一角色的訊息合併；對話一定從使用者開始、以使用者結束
    （目前的 Claude 模型不接受 assistant 預填）。
    """
    system, out = [], []
    for m in messages:
        role = m.get("role")
        if role == "system":
            text = _plain_text(m.get("content")).strip()
            if text:
                system.append(text)
            continue
        role = "assistant" if role == "assistant" else "user"
        blocks = _claude_blocks(m.get("content"))
        if not blocks:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": blocks})
    if not out or out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": [{"type": "text", "text": "（接續先前的對話）"}]})
    if out[-1]["role"] != "user":
        out.append({"role": "user", "content": [{"type": "text", "text": "請繼續。"}]})
    return "\n\n".join(system), out


def claude_schema(schema: dict) -> dict:
    """把程式用的 JSON schema 轉成 Claude 結構化輸出接受的格式：
    每個物件加上 additionalProperties: false，不支援的限制（minItems 4、maxLength…）移到 description。"""
    return _sdk().transform_schema(schema)


class ClaudeEngine:
    """Claude API（官方 anthropic 套件）。"""

    backend = "claude"
    device = ""
    spec_type = "none"
    n_max = 0

    def __init__(self, api_key: str, model: str = "claude-opus-5-5", effort: str = "low",
                 base_url: str | None = None, max_retries: int = 2):
        self.api_key = (api_key or "").strip()
        self.model = (model or "claude-opus-5-5").strip()
        self.effort = effort if effort in EFFORTS else "low"
        self.base_url = (base_url or "").strip() or None
        self.max_retries = max_retries
        self.client = None
        self.max_output = 0                  # start() 從 Models API 讀到的輸出上限
        self._lock = threading.Lock()
        # 模型或帳號不支援時（HTTP 400）關掉的功能，這次程式執行期間記住
        self._use = {"fallbacks": self.model in FALLBACK_MODELS, "thinking": not _NO_ADAPTIVE.match(self.model),
                     "effort": True, "format": True}

    @property
    def label(self) -> str:
        return f"Claude（{self.model}）"

    def _client(self):
        with self._lock:
            if self.client is None:
                if not self.api_key:
                    raise RuntimeError("沒有填 Claude API 金鑰")
                anthropic = _sdk()
                # 連線最多等 15 秒；串流中途超過 120 秒沒有任何資料（API 平常會送 ping）才算逾時
                self.client = anthropic.Anthropic(api_key=self.api_key, base_url=self.base_url,
                                                  max_retries=self.max_retries,
                                                  timeout=anthropic.Timeout(120.0, connect=15.0))
            return self.client

    def _error(self, e: Exception, call: _ClaudeCall | None = None) -> RuntimeError:
        """把 SDK 的例外換成給使用者看的中文說明。"""
        if call is not None and call.aborted:
            return RuntimeError(CANCELLED)
        if isinstance(e, RuntimeError):
            return e
        a = _sdk()
        msg = getattr(e, "message", "") or str(e)
        body = getattr(e, "body", None)
        err = body.get("error", body) if isinstance(body, dict) else {}
        kind = err.get("type", "") if isinstance(err, dict) else ""
        detail = err.get("message", "") if isinstance(err, dict) else ""
        if isinstance(e, a.AuthenticationError):
            return RuntimeError("Claude API 金鑰錯誤或已失效")
        if isinstance(e, a.PermissionDeniedError):
            return RuntimeError(f"這個 Claude API 金鑰沒有權限使用 {self.model}" + (f"（{detail[:150]}）" if detail else ""))
        if isinstance(e, a.NotFoundError):
            return RuntimeError(f"找不到模型 {self.model}")
        if isinstance(e, a.RateLimitError):
            return RuntimeError("Claude API 請求太頻繁或超過用量上限，請稍後再試")
        if isinstance(e, a.APITimeoutError):
            return RuntimeError("Claude API 沒有回應（逾時）")
        if isinstance(e, a.APIConnectionError):
            cause = e.__cause__ or e
            return RuntimeError("連不上 Claude API：" + (net.explain(cause) if isinstance(cause, ssl.SSLError)
                                                        else str(cause) or "網路錯誤"))
        if isinstance(e, a.APIStatusError):
            low = (detail or msg).lower()
            if e.status_code == 402 or "credit balance" in low or "billing" in low:
                return RuntimeError("Claude API 額度不足，請到 Anthropic 主控台儲值")
            if e.status_code >= 500 or kind in ("overloaded_error", "api_error"):
                return RuntimeError("Claude API 伺服器忙碌，請稍後再試")
            return RuntimeError(f"Claude API 拒絕這個請求：{(detail or msg)[:300]}")
        if isinstance(e, (OSError, a.APIError)) or type(e).__module__.startswith(("httpx", "httpcore")):
            return RuntimeError(f"與 Claude API 的連線中斷：{e or type(e).__name__}")
        return RuntimeError(str(e) or type(e).__name__)

    def _adapt(self, e) -> bool:
        """400 是因為模型或帳號不支援某個功能時關掉它；有調整就回 True（呼叫端重送）。"""
        if getattr(e, "status_code", 0) != 400:
            return False
        body = getattr(e, "body", None)
        err = body.get("error", body) if isinstance(body, dict) else {}
        text = ((err.get("message", "") if isinstance(err, dict) else "") or getattr(e, "message", "")).lower()
        for key, words in (("fallbacks", ("fallback",)), ("format", ("output_config.format", "structured output",
                                                                    "output format", "json_schema")),
                           ("effort", ("effort",)), ("thinking", ("thinking",))):
            if self._use[key] and any(w in text for w in words):
                self._use[key] = False
                return True
        return False

    def _params(self, system: str, msgs: list[dict], visible: int, schema: dict | None) -> dict:
        """組出 beta.messages.stream 的參數。不送 temperature（目前的模型不接受）。"""
        limit = visible + THINKING_HEADROOM
        if self.max_output:
            limit = min(limit, self.max_output)
        p = {"model": self.model, "max_tokens": limit, "messages": msgs}
        if system:
            p["system"] = system
        if self._use["thinking"]:
            p["thinking"] = {"type": "adaptive"}
        output = {}
        if self._use["effort"]:
            output["effort"] = self.effort
        if schema is not None:
            output["format"] = {"type": "json_schema", "schema": claude_schema(schema)}
        if output:
            p["output_config"] = output
        if self._use["fallbacks"]:
            p["betas"] = [FALLBACK_BETA]
            p["fallbacks"] = "default"
        return p

    def _run(self, messages: list[dict], visible: int, schema: dict | None, call: _ClaudeCall):
        """送出串流請求。逐段 yield ("text", 文字)，最後 yield ("final", 完整訊息, 開始時間)。"""
        system, msgs = claude_messages(messages)
        if schema is not None and not self._use["format"]:     # 不支援結構化輸出：改用提示詞要求
            system = (system + _schema_note(schema)).strip()
        client = self._client()
        yielded = False
        for _ in range(5):
            params = self._params(system, msgs, visible, schema if self._use["format"] else None)
            if call.aborted:
                raise RuntimeError(CANCELLED)
            try:
                with client.beta.messages.stream(**params) as stream:
                    call.attach(stream)
                    try:
                        started = time.monotonic()
                        for event in stream:
                            if call.aborted:
                                break
                            if event.type == "content_block_delta" and event.delta.type == "text_delta" \
                                    and event.delta.text:
                                yielded = True
                                yield "text", event.delta.text
                        if call.aborted:
                            raise RuntimeError(CANCELLED)
                        final = stream.get_final_message()
                    finally:
                        call.detach()
                yield "final", final, started
                return
            except Exception as e:
                if call.aborted:
                    raise RuntimeError(CANCELLED) from None
                if not yielded and self._adapt(e):
                    if schema is not None and not self._use["format"] and _schema_note(schema) not in system:
                        system = (system + _schema_note(schema)).strip()
                    continue
                raise self._error(e, call) from None
        raise RuntimeError("Claude API 一直拒絕這個請求")

    # ── 介面 ──
    def start(self, timeout: float = 60):
        """用 Models API 查一次模型（不花費用），確認金鑰和模型名稱都對。失敗時丟出 RuntimeError（中文說明）。"""
        client = self._client()
        try:
            info = client.with_options(timeout=min(timeout, 30), max_retries=1).models.retrieve(self.model)
        except Exception as e:
            raise self._error(e) from None
        self.max_output = int(getattr(info, "max_tokens", 0) or 0)

    def stop(self):
        with self._lock:
            client, self.client = self.client, None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def chat(self, messages: list[dict], temperature=None, max_tokens=None, holder: list | None = None):
        """串流對話。逐段 yield ("text", 文字)，最後 yield ("done", 統計)。temperature 不使用（模型不接受）。"""
        call = _ClaudeCall()
        if holder is not None:
            holder.append(call)
        said = False
        for item in self._run(messages, max_tokens or config.MAX_TOKENS, None, call):
            if item[0] == "text":
                said = True
                yield item
                continue
            _, final, started = item
            stats = {}
            usage = getattr(final, "usage", None)
            n = int(getattr(usage, "output_tokens", 0) or 0) if usage else 0
            if n:
                stats["predicted_n"] = n            # 包含思考的 token
                stats["prompt_n"] = int(getattr(usage, "input_tokens", 0) or 0)
                elapsed = time.monotonic() - started
                if elapsed > 0:
                    stats["predicted_per_second"] = n / elapsed
            if final.stop_reason == "refusal":    # 安全機制拒答（備援模型也拒絕）：說一句抱歉，不要當成錯誤
                stats["refusal"] = True
                yield "text", ("\n\n" if said else "") + REFUSAL_TEXT
            elif final.stop_reason == "max_tokens":
                stats["truncated"] = True
            yield "done", stats

    def ask_json(self, messages: list[dict], schema: dict, max_tokens: int = 80, holder: list | None = None) -> dict:
        """要 Claude 輸出符合 schema 的 JSON（結構化輸出），回傳 dict。"""
        call = _ClaudeCall()
        if holder is not None:
            holder.append(call)
        visible = max_tokens
        for attempt in range(2):
            final = None
            for item in self._run(messages, visible, schema, call):
                if item[0] == "final":
                    final = item[1]
            if final.stop_reason == "refusal":
                raise RuntimeError("Claude 拒絕回答這個請求")
            text = "".join(b.text for b in final.content if getattr(b, "type", "") == "text")
            try:
                return conform(first_json(text), schema)
            except ValueError:
                if attempt == 0 and final.stop_reason == "max_tokens":
                    visible = max(visible * 4, 2048)       # 被截斷：給多一點額度再試一次
                    continue
                raise RuntimeError("Claude 沒有回覆符合格式的 JSON") from None
        raise RuntimeError("Claude 沒有回覆符合格式的 JSON")
