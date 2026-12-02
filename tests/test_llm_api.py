"""API 模型引擎測試（app/llm_api.py）。不連外網、不需要 API 金鑰、不花費用。

1. OpenAIEngine 接本機真的 llama-server（0.8b 模型）：串流對話、ask_json（技能與搜尋的真實 schema）、中斷。
2. OpenAIEngine 接假伺服器：max_tokens／temperature／json_schema 被拒絕時改寫法並記住、推理模型額度不足重試、
   401／429／404、連不上、中斷、連線沿用。
3. ClaudeEngine 接假的 Messages API：請求內容（沒有 temperature、effort、結構化輸出、system、圖片）、
   串流、拒答、401、伺服器忙碌、不支援備援時自動關掉、中斷。

執行：.venv\\Scripts\\python.exe tests\\test_llm_api.py          （加 --no-llama 跳過第 1 部分）
"""
import base64
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import llm_api  # noqa: E402
from app.engine import abort  # noqa: E402
from app.llm_api import REFUSAL_TEXT, ClaudeEngine, OpenAIEngine  # noqa: E402
from app.search import DECIDE, SCHEMA as SEARCH_SCHEMA  # noqa: E402
from app.jobs.report import OUTLINE_SCHEMA  # noqa: E402

failures = []
passed = 0


def check(name, got, want):
    global passed
    if got != want:
        failures.append(f"{name}: got {got!r}, want {want!r}")
    else:
        passed += 1


def raises(name, fn, contains):
    """fn() 要丟出 RuntimeError，訊息包含 contains。"""
    global passed
    try:
        fn()
    except RuntimeError as e:
        if contains in str(e):
            passed += 1
        else:
            failures.append(f"{name}: message {str(e)!r} lacks {contains!r}")
        return str(e)
    except Exception as e:
        failures.append(f"{name}: raised {type(e).__name__}: {e}")
        return None
    failures.append(f"{name}: no error")


def section(title):
    print(f"── {title}", flush=True)


# 技能判斷（app/skills.py decide）實際送出的 schema：最上層 anyOf
YT = {"type": "object", "additionalProperties": False, "required": ["mode", "query"],
      "properties": {"mode": {"type": "string", "enum": ["song", "artist", "stop", "pause", "resume"]},
                     "query": {"type": "string"}}}
SKILL_SCHEMA = {"anyOf": [
    {"type": "object", "additionalProperties": False, "required": ["request", "tool"],
     "properties": {"request": {"type": "boolean"}, "tool": {"type": "string", "enum": ["none"]}}},
    {"type": "object", "additionalProperties": False, "required": ["request", "tool", "arguments"],
     "properties": {"request": {"type": "boolean"}, "tool": {"type": "string", "enum": ["yt_music"]},
                    "arguments": YT}}]}
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0fake-jpeg").decode()


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass                    # 用戶端中斷後還在寫入的錯誤（BrokenPipe 等）不用印出來


def serve(handler_cls):
    server = QuietServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    state: dict = {}

    def log_message(self, *args):
        pass

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n)) if n else None

    def send_json(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def start_sse(self, delay_headers=0.0):
        time.sleep(delay_headers)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def sse(self, data, event=None):
        text = (f"event: {event}\n" if event else "") + f"data: {data if isinstance(data, str) else json.dumps(data)}\n\n"
        self.wfile.write(text.encode())
        self.wfile.flush()


# ═════════ 第 2 部分：OpenAI 相容 API 的假伺服器（行為像 OpenAI 的推理模型） ═════════

class OpenAIMock(Handler):
    state = {"requests": [], "reject_json_object": False, "reasoning": False, "models": 200, "chat_status": 200}

    def do_GET(self):
        self.state["requests"].append(("GET", self.path, dict(self.headers), None, self.client_address[1]))
        if self.path != "/v1/models":
            return self.send_json(404, {"error": {"message": "not found"}})
        if self.headers.get("Authorization") != "Bearer good":
            return self.send_json(401, {"error": {"message": "Incorrect API key provided: bad.",
                                                  "type": "invalid_request_error", "code": "invalid_api_key"}})
        if self.state["models"] != 200:
            return self.send_json(self.state["models"], {"error": {"message": "nope"}})
        self.send_json(200, {"object": "list", "data": [{"id": "mock-model", "object": "model"}]})

    def do_POST(self):
        body = self.body()
        self.state["requests"].append(("POST", self.path, dict(self.headers), body, self.client_address[1]))
        if self.headers.get("Authorization") != "Bearer good":
            return self.send_json(401, {"error": {"message": "Incorrect API key provided", "code": "invalid_api_key"}})
        status = self.state["chat_status"]
        if status != 200:
            msg = "You exceeded your current quota, please check your plan and billing details." \
                if status == 429 else "The model `nope` does not exist" if status == 404 else "boom"
            return self.send_json(status, {"error": {"message": msg, "type": "insufficient_quota" if status == 429 else ""}})
        if "max_tokens" in body:
            return self.send_json(400, {"error": {
                "message": "Unsupported parameter: 'max_tokens' is not supported with this model. "
                           "Use 'max_completion_tokens' instead.",
                "type": "invalid_request_error", "param": "max_tokens", "code": "unsupported_parameter"}})
        if "temperature" in body and body["temperature"] != 1:
            return self.send_json(400, {"error": {
                "message": f"Unsupported value: 'temperature' does not support {body['temperature']} with this model. "
                           "Only the default (1) value is supported.",
                "type": "invalid_request_error", "param": "temperature", "code": "unsupported_value"}})
        fmt = (body.get("response_format") or {}).get("type")
        if fmt == "json_schema" or (fmt == "json_object" and self.state["reject_json_object"]):
            return self.send_json(400, {"error": {
                "message": f"Invalid parameter: 'response_format' of type '{fmt}' is not supported with this model.",
                "type": "invalid_request_error", "param": "response_format"}})
        if body.get("stream"):
            self.start_sse()
            if self.state.get("slow"):
                for i in range(100):
                    self.sse({"choices": [{"index": 0, "delta": {"content": f"字{i}"}}]})
                    time.sleep(0.1)
            else:
                for piece in ("你", "好", "！"):
                    self.sse({"choices": [{"index": 0, "delta": {"content": piece}}]})
                if (body.get("stream_options") or {}).get("include_usage"):
                    self.sse({"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 3}})
            self.sse("[DONE]")
            return
        budget = body.get("max_completion_tokens", 0)
        if self.state["reasoning"] and budget < 5000:      # 推理模型：額度都花在思考上
            return self.send_json(200, {"choices": [{"index": 0, "finish_reason": "length",
                                                     "message": {"role": "assistant", "content": ""}}]})
        content = '好的，結果如下：\n```json\n{"search": true, "query": "台北 天氣", "extra": 1}\n```'
        self.send_json(200, {"choices": [{"index": 0, "finish_reason": "stop",
                                          "message": {"role": "assistant", "content": content}}]})


def posts():
    return [r for r in OpenAIMock.state["requests"] if r[0] == "POST"]


def test_openai_mock():
    section("OpenAIEngine × 假伺服器")
    server, port = serve(OpenAIMock)
    base = f"http://127.0.0.1:{port}/v1/"           # 結尾的斜線要去掉
    st = OpenAIMock.state

    raises("openai bad key", lambda: OpenAIEngine(base, "bad", "m").start(), "API 金鑰錯誤或已失效")
    eng = OpenAIEngine(base, "good", "")
    eng.start()
    check("openai model from /models", eng.model, "mock-model")
    check("openai label", eng.label, "API（mock-model）")
    check("openai duck attrs", (eng.backend, eng.device, eng.spec_type, eng.n_max), ("openai", "", "none", 0))
    st["models"] = 404
    OpenAIEngine(base, "good", "x").start()          # 沒有 /models 的伺服器也算正常
    passed_404 = True
    st["models"] = 200
    check("openai /models 404 ok", passed_404, True)

    # 串流：max_tokens 和 temperature 被拒絕 → 換 max_completion_tokens、拿掉 temperature
    st["requests"].clear()
    out = list(eng.chat([{"role": "system", "content": "你是助理"}, {"role": "user", "content": "嗨"}],
                        temperature=0.7, max_tokens=50))
    check("openai chat text", "".join(v for k, v in out if k == "text"), "你好！")
    check("openai chat done", out[-1][0], "done")
    check("openai chat predicted_n", out[-1][1].get("predicted_n"), 3)
    check("openai chat speed", "predicted_per_second" in out[-1][1], True)
    check("openai chat retries", len(posts()), 3)
    last = posts()[-1][3]
    check("openai chat body", (last.get("max_completion_tokens"), "temperature" in last, last["stream"],
                               last["model"]), (50 + OpenAIEngine.REASONING_HEADROOM, False, True, "mock-model"))
    check("openai path", posts()[-1][1], "/v1/chat/completions")
    st["requests"].clear()
    list(eng.chat([{"role": "user", "content": "再一次"}]))
    check("openai remembers quirks", len(posts()), 1)

    # ask_json：json_schema 被拒絕 → json_object（加上 schema 說明）；回覆夾雜文字也要取出 JSON，
    # schema 有 additionalProperties: false 時去掉多的欄位
    st["requests"].clear()
    got = eng.ask_json([{"role": "user", "content": "台北天氣"}], dict(SEARCH_SCHEMA, additionalProperties=False))
    check("openai ask_json value", got, {"search": True, "query": "台北 天氣"})
    sent = posts()[-1][3]
    check("openai ask_json json_object", sent.get("response_format"), {"type": "json_object"})
    check("openai ask_json schema note", "JSON Schema" in sent["messages"][0]["content"], True)
    check("openai ask_json note in system", sent["messages"][0]["role"], "system")
    # 連線沿用：連續兩次 ask_json 走同一條連線（同一個用戶端埠）
    st["requests"].clear()
    eng.ask_json([{"role": "user", "content": "a"}], SEARCH_SCHEMA)
    eng.ask_json([{"role": "user", "content": "b"}], SEARCH_SCHEMA)
    check("openai keep-alive reuse", posts()[0][4] == posts()[1][4], True)
    check("openai remembers json mode", len(posts()), 2)

    # json_object 也不支援 → 純提示詞；推理模型第一次額度不夠（finish_reason=length）→ 加額度重試
    st["reject_json_object"], st["reasoning"] = True, True
    eng2 = OpenAIEngine(base, "good", "mock-model")
    st["requests"].clear()
    got = eng2.ask_json([{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}], SEARCH_SCHEMA,
                        max_tokens=80)
    check("openai plain-prompt json", got, {"search": True, "query": "台北 天氣", "extra": 1})
    check("openai no response_format", "response_format" in posts()[-1][3], False)
    check("openai grew budget", posts()[-1][3].get("max_completion_tokens", 0) >= 5000, True)
    check("openai schema note merged", posts()[-1][3]["messages"][0]["content"].startswith("sys"), True)
    st["reject_json_object"], st["reasoning"] = False, False
    raises("openai json mismatch", lambda: eng2.ask_json([{"role": "user", "content": "q"}], OUTLINE_SCHEMA),
           "JSON")

    # 錯誤訊息
    for status, want in ((429, "額度"), (404, "找不到模型"), (500, "伺服器忙碌")):
        st["chat_status"] = status
        raises(f"openai {status}", lambda: list(eng.chat([{"role": "user", "content": "x"}])), want)
    st["chat_status"] = 200
    raises("openai no key header", lambda: list(OpenAIEngine(base, "", "m").chat([{"role": "user", "content": "x"}])),
           "API 金鑰錯誤")
    check("openai no auth header sent", "Authorization" in posts()[-1][2], False)
    raises("openai refused", lambda: OpenAIEngine("http://127.0.0.1:9/v1", "", "m").start(), "連不上 API 伺服器")
    raises("openai bad url", lambda: OpenAIEngine("api.openai.com/v1", "k", "m").start(), "網址")
    raises("openai empty url", lambda: OpenAIEngine("", "k", "m").start(), "沒有填 API 網址")

    # 中斷：另一個執行緒呼叫 engine.abort(holder 裡的物件)
    st["slow"] = True
    holder = []
    t0 = time.monotonic()
    threading.Timer(0.5, lambda: [abort(h) for h in holder]).start()
    pieces, err = [], None
    try:
        for kind, value in eng.chat([{"role": "user", "content": "長篇"}], holder=holder):
            pieces.append(value)
    except RuntimeError as e:
        err = str(e)
    took = time.monotonic() - t0
    st["slow"] = False
    check("openai abort stops quickly", took < 2.0, True)
    check("openai abort message", err, "已取消")
    check("openai abort got some text", 0 < len(pieces) < 100, True)
    abort(holder[0])                                   # 已經結束的請求再 abort 也不會出錯
    eng.stop()
    server.shutdown()


# ═════════ 第 3 部分：Claude Messages API 的假伺服器 ═════════

class ClaudeMock(Handler):
    state = {"requests": [], "mode": "text", "reject_fallbacks": False}

    def key(self):
        """anthropic 2.x 用 Authorization: Bearer 送金鑰，舊版用 x-api-key，兩種都收。"""
        auth = self.headers.get("Authorization") or ""
        return self.headers.get("x-api-key") or (auth[7:] if auth.startswith("Bearer ") else "")

    def do_GET(self):
        self.state["requests"].append(("GET", self.path, dict(self.headers), None))
        if self.key() != "sk-good":
            return self.send_json(401, {"type": "error", "error": {"type": "authentication_error",
                                                                   "message": "invalid x-api-key"}})
        model = self.path.split("?")[0].rsplit("/", 1)[-1]
        if model not in ("claude-opus-5-5", "claude-haiku-5-5"):
            return self.send_json(404, {"type": "error", "error": {"type": "not_found_error",
                                                                   "message": f"model: {model}"}})
        self.send_json(200, {"type": "model", "id": model, "display_name": model,
                             "created_at": "2026-10-01T00:00:00Z", "max_input_tokens": 1000000, "max_tokens": 128000})

    def do_POST(self):
        body = self.body()
        self.state["requests"].append(("POST", self.path, dict(self.headers), body))
        if self.key() != "sk-good":
            return self.send_json(401, {"type": "error", "error": {"type": "authentication_error",
                                                                   "message": "invalid x-api-key"}})
        mode = self.state["mode"]
        if mode == "overloaded529":
            return self.send_json(529, {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
        if self.state["reject_fallbacks"] and "fallbacks" in body:
            return self.send_json(400, {"type": "error", "error": {
                "type": "invalid_request_error", "message": "fallbacks: Extra inputs are not permitted"}})
        self.start_sse(delay_headers=3.0 if mode == "slow_headers" else 0)
        self.sse({"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 20, "output_tokens": 1}}},
            "message_start")
        self.sse({"type": "content_block_start", "index": 0,
                  "content_block": {"type": "thinking", "thinking": "", "signature": ""}}, "content_block_start")
        self.sse({"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig"}},
                 "content_block_delta")
        self.sse({"type": "content_block_stop", "index": 0}, "content_block_stop")
        stop = "end_turn"
        if mode == "refusal":
            stop = "refusal"
        else:
            if body.get("output_config", {}).get("format") or mode == "json_text":
                pieces = ['{"search": true, ', '"query": "台北 天氣"}']
            elif mode in ("slow", "slow_headers"):
                pieces = [f"字{i}" for i in range(100)]
            else:
                pieces = ["你好", "，我是 Claude。"]
            self.sse({"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
                     "content_block_start")
            for i, piece in enumerate(pieces):
                self.sse({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": piece}},
                         "content_block_delta")
                if mode in ("slow", "slow_headers"):
                    time.sleep(0.1)
                if mode == "overloaded_midstream" and i == 0:
                    self.sse({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}, "error")
                    return
            self.sse({"type": "content_block_stop", "index": 1}, "content_block_stop")
        delta = {"stop_reason": stop, "stop_sequence": None}
        if stop == "refusal":
            delta["stop_details"] = {"type": "refusal", "category": "cyber", "explanation": None}
        self.sse({"type": "message_delta", "delta": delta, "usage": {"output_tokens": 42}}, "message_delta")
        self.sse({"type": "message_stop"}, "message_stop")


def claude_posts():
    return [r for r in ClaudeMock.state["requests"] if r[0] == "POST"]


def test_claude_mock():
    section("ClaudeEngine × 假 Messages API")
    server, port = serve(ClaudeMock)
    base = f"http://127.0.0.1:{port}"
    st = ClaudeMock.state

    raises("claude empty key", lambda: ClaudeEngine("", base_url=base).start(), "沒有填 Claude API 金鑰")
    raises("claude bad key", lambda: ClaudeEngine("sk-bad", base_url=base).start(), "Claude API 金鑰錯誤或已失效")
    raises("claude unknown model", lambda: ClaudeEngine("sk-good", "claude-nope", base_url=base).start(),
           "找不到模型 claude-nope")
    eng = ClaudeEngine("sk-good", base_url=base)
    eng.start()
    check("claude defaults", (eng.model, eng.effort, eng.label, eng.backend, eng.device, eng.spec_type, eng.n_max),
          ("claude-opus-5-5", "low", "Claude（claude-opus-5-5）", "claude", "", "none", 0))
    check("claude max_output", eng.max_output, 128000)

    # 串流對話與請求內容
    st["requests"].clear()
    messages = [
        {"role": "system", "content": "你是語音助理。"},
        {"role": "assistant", "content": "（上一輪的回覆）"},          # 歷史從 assistant 開始
        {"role": "user", "content": "第一句"},
        {"role": "user", "content": [{"type": "text", "text": "看這張"},
                                     {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{JPEG}"}}]},
    ]
    out = list(eng.chat(messages, temperature=0.7, max_tokens=300))
    check("claude chat text", "".join(v for k, v in out if k == "text"), "你好，我是 Claude。")
    check("claude chat done", out[-1][0], "done")
    check("claude predicted_n", out[-1][1].get("predicted_n"), 42)
    check("claude speed", out[-1][1].get("predicted_per_second", 0) > 0, True)
    _, path, headers, body = claude_posts()[-1]
    check("claude path", path.split("?")[0], "/v1/messages")
    check("claude no temperature", "temperature" in body, False)
    check("claude stream", body.get("stream"), True)
    check("claude system", body.get("system"), "你是語音助理。")
    check("claude effort", body.get("output_config"), {"effort": "low"})
    check("claude thinking", body.get("thinking"), {"type": "adaptive"})
    check("claude fallbacks", body.get("fallbacks"), "default")
    check("claude beta header", "server-side-fallback-2026-07-01" in headers.get("anthropic-beta", ""), True)
    check("claude max_tokens headroom", body.get("max_tokens"), 300 + llm_api.THINKING_HEADROOM)
    msgs = body["messages"]
    check("claude roles", [m["role"] for m in msgs], ["user", "assistant", "user"])
    check("claude merged user blocks", [b["type"] for b in msgs[2]["content"]], ["text", "image", "text"])
    img = msgs[2]["content"][1]
    check("claude image block", img, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                                  "data": JPEG}})

    # 沒有在 FALLBACK_MODELS 裡的模型（Haiku 5.5）不送 fallbacks
    haiku = ClaudeEngine("sk-good", "claude-haiku-5-5", effort="medium", base_url=base)
    list(haiku.chat([{"role": "user", "content": "嗨"}]))
    body = claude_posts()[-1][3]
    check("claude haiku no fallbacks", ("fallbacks" in body, body["output_config"]), (False, {"effort": "medium"}))
    check("claude default max_tokens", body["max_tokens"], llm_api.config.MAX_TOKENS + llm_api.THINKING_HEADROOM)

    # ask_json：結構化輸出（schema 會補上 additionalProperties: false）
    st["requests"].clear()
    got = eng.ask_json([{"role": "system", "content": "判斷"}, {"role": "user", "content": "台北天氣"}],
                       SEARCH_SCHEMA, max_tokens=80)
    check("claude ask_json", got, {"search": True, "query": "台北 天氣"})
    body = claude_posts()[-1][3]
    fmt = body["output_config"].get("format", {})
    check("claude format type", fmt.get("type"), "json_schema")
    check("claude format additionalProperties", fmt.get("schema", {}).get("additionalProperties"), False)
    check("claude format keeps effort", body["output_config"].get("effort"), "low")
    check("claude original schema untouched", "additionalProperties" in SEARCH_SCHEMA, False)
    outline = llm_api.claude_schema(OUTLINE_SCHEMA)
    check("claude schema drops minItems 4", ("minItems" in outline["properties"]["sections"],
                                              "maxItems" in outline["properties"]["sections"]), (False, False))
    skill = llm_api.claude_schema(SKILL_SCHEMA)
    check("claude schema anyOf kept", len(skill.get("anyOf", [])), 2)

    # 拒答：對話說一句抱歉；ask_json 丟錯（呼叫端當成不用工具／不搜尋）
    st["mode"] = "refusal"
    out = list(eng.chat([{"role": "user", "content": "x"}]))
    check("claude refusal text", [v for k, v in out if k == "text"], [REFUSAL_TEXT])
    check("claude refusal flag", out[-1][1].get("refusal"), True)
    raises("claude refusal ask_json", lambda: eng.ask_json([{"role": "user", "content": "x"}], SEARCH_SCHEMA), "拒絕")

    # 伺服器忙碌：串流中途的 error 事件、529
    st["mode"] = "overloaded_midstream"
    raises("claude overloaded midstream", lambda: list(eng.chat([{"role": "user", "content": "x"}])), "伺服器忙碌")
    st["mode"] = "overloaded529"
    busy = ClaudeEngine("sk-good", base_url=base, max_retries=0)
    raises("claude 529", lambda: list(busy.chat([{"role": "user", "content": "x"}])), "伺服器忙碌")
    st["mode"] = "text"
    raises("claude chat bad key", lambda: list(ClaudeEngine("sk-bad", base_url=base).chat(
        [{"role": "user", "content": "x"}])), "Claude API 金鑰錯誤或已失效")

    # 不支援 fallbacks 的帳號／平台：自動拿掉重送，之後記住
    st["reject_fallbacks"] = True
    fb = ClaudeEngine("sk-good", base_url=base)
    st["requests"].clear()
    out = list(fb.chat([{"role": "user", "content": "x"}]))
    check("claude no-fallback retry text", "".join(v for k, v in out if k == "text"), "你好，我是 Claude。")
    check("claude no-fallback retries", ["fallbacks" in r[3] for r in claude_posts()], [True, False])
    list(fb.chat([{"role": "user", "content": "x"}]))
    check("claude no-fallback remembered", len(claude_posts()), 3)
    st["reject_fallbacks"] = False

    # 中斷：串流途中
    st["mode"] = "slow"
    holder = []
    t0 = time.monotonic()
    threading.Timer(0.5, lambda: [abort(h) for h in holder]).start()
    pieces, err = [], None
    try:
        for kind, value in eng.chat([{"role": "user", "content": "長篇"}], holder=holder):
            pieces.append(value)
    except RuntimeError as e:
        err = str(e)
    took = time.monotonic() - t0
    check("claude abort stops quickly", took < 2.0, True)
    check("claude abort message", err, "已取消")
    check("claude abort got some text", 0 < len(pieces) < 100, True)
    abort(holder[0])
    print(f"   abort mid-stream: stopped after {took:.2f}s, {len(pieces)} pieces")
    # 中斷：還在等回應標頭時（假伺服器 3 秒後才回）→ 一收到標頭就停
    st["mode"] = "slow_headers"
    holder = []
    t0 = time.monotonic()
    threading.Timer(0.3, lambda: [abort(h) for h in holder]).start()
    err = None
    try:
        list(eng.chat([{"role": "user", "content": "長篇"}], holder=holder))
    except RuntimeError as e:
        err = str(e)
    took = time.monotonic() - t0
    check("claude abort before headers", err, "已取消")
    check("claude abort before headers bounded", took < 4.5, True)
    print(f"   abort before headers: stopped after {took:.2f}s (server sends headers at 3s)")
    st["mode"] = "text"
    # 中斷後同一個引擎還能正常用（連線池裡沒有壞掉的連線）
    out = list(eng.chat([{"role": "user", "content": "再一次"}]))
    check("claude usable after abort", "".join(v for k, v in out if k == "text"), "你好，我是 Claude。")
    eng.stop()
    server.shutdown()


# ═════════ 不需要伺服器的部分 ═════════

def test_helpers():
    section("轉換與 JSON 工具")
    system, msgs = llm_api.claude_messages([
        {"role": "system", "content": "A"}, {"role": "user", "content": "  "},
        {"role": "assistant", "content": "答"}, {"role": "system", "content": "B"}])
    check("claude_messages system", system, "A\n\nB")
    check("claude_messages starts/ends with user", [m["role"] for m in msgs], ["user", "assistant", "user"])
    check("first_json fenced", llm_api.first_json('說明\n```json\n{"a": 1}\n```'), {"a": 1})
    check("first_json skips non-object", llm_api.first_json('[1] {"b": {"c": 2}} {"d": 3}'), {"b": {"c": 2}})
    check("conform enum case", llm_api.conform({"request": True, "tool": "YT_MUSIC",
                                                "arguments": {"mode": "Song", "query": "x"}}, SKILL_SCHEMA),
          {"request": True, "tool": "yt_music", "arguments": {"mode": "song", "query": "x"}})
    check("conform anyOf first", llm_api.conform({"request": False, "tool": "none"}, SKILL_SCHEMA),
          {"request": False, "tool": "none"})
    for name, value in (("missing", {"search": True}), ("type", {"search": "yes", "query": ""}),
                        ("enum", {"request": True, "tool": "other"})):
        try:
            llm_api.conform(value, SEARCH_SCHEMA if name != "enum" else SKILL_SCHEMA)
            failures.append(f"conform {name}: accepted")
        except ValueError:
            check(f"conform rejects {name}", True, True)
    # import app.llm_api 不會順便載入 anthropic（它要兩三秒）
    code = "import sys; sys.path.insert(0, '.'); import app.llm_api; print('anthropic' in sys.modules)"
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    check("lazy anthropic import", r.stdout.strip(), "False")


# ═════════ 第 1 部分：本機真的 llama-server ═════════

def test_llama():
    section("OpenAIEngine × 本機 llama-server（0.8b）")
    from app.engine import LlamaEngine
    from app.skills import ROUTER
    eng = LlamaEngine(model="0.8b")
    t0 = time.monotonic()
    try:
        eng.start()
    except Exception as e:
        failures.append(f"llama start: {e}")
        return
    print(f"   llama-server on port {eng.port} ({eng.backend} {eng.device}) in {time.monotonic() - t0:.0f}s")
    try:
        api = OpenAIEngine(f"http://127.0.0.1:{eng.port}/v1", "", "local")
        api.start()
        check("llama /models listed", len(api.models) >= 1, True)
        out = list(api.chat([{"role": "system", "content": "你是語音助理，用繁體中文簡短回答。"},
                             {"role": "user", "content": "用一句話介紹台北。"}], max_tokens=60))
        text = "".join(v for k, v in out if k == "text")
        print(f"   chat: {text[:60]!r} stats n={out[-1][1].get('predicted_n')} "
              f"{out[-1][1].get('predicted_per_second', 0):.0f} tok/s")
        check("llama chat text", len(text) > 0, True)
        check("llama chat timings", out[-1][1].get("predicted_n", 0) > 0, True)
        check("llama no quirks needed", api._quirks, {"max_key": "max_tokens", "temperature": True,
                                                      "stream_options": True, "json": "json_schema"})
        history = [{"role": "system", "content": "你是語音助理。"}]
        for question in ("今天台北天氣怎麼樣？", "你好"):
            ask = history + [{"role": "user", "content": DECIDE.format(question=question)}]
            got = api.ask_json(ask, SEARCH_SCHEMA)
            print(f"   search decide {question!r}: {got}")
            check(f"llama search schema {question}", (type(got.get("search")), type(got.get("query"))), (bool, str))
        tools = "## 工具：yt_music（YouTube 音樂）\n播放音樂。參數格式：" + json.dumps(YT, ensure_ascii=False)
        for question in ("播放周杰倫的晴天", "你喜歡什麼音樂？"):
            ask = history + [{"role": "user", "content": ROUTER.format(question=question, tools=tools)}]
            got = api.ask_json(ask, SKILL_SCHEMA, max_tokens=160)
            print(f"   skill decide {question!r}: {got}")
            check(f"llama skill schema {question}", type(got.get("request")), bool)
            check(f"llama skill tool {question}", got.get("tool") in ("none", "yt_music"), True)
        got = api.ask_json([{"role": "user", "content": "主題：台灣的夜市文化。請訂報告標題與 4 到 6 個章節名稱。"}],
                           OUTLINE_SCHEMA, max_tokens=320)
        print(f"   outline: {got}")
        check("llama outline", (type(got.get("title")), 4 <= len(got.get("sections", [])) <= 6), (str, True))
        # 中斷真的生成
        holder, pieces, err = [], [], None
        t0 = time.monotonic()
        try:
            for kind, value in api.chat([{"role": "user", "content": "請寫一篇一千字的文章介紹台灣歷史。"}],
                                        max_tokens=1500, holder=holder):
                pieces.append(value)
                if len(pieces) == 5:
                    threading.Thread(target=lambda: [abort(h) for h in holder]).start()
        except RuntimeError as e:
            err = str(e)
        check("llama abort", err, "已取消")
        check("llama abort quick", time.monotonic() - t0 < 10, True)
        print(f"   abort after {len(pieces)} pieces")
        api.stop()
    finally:
        eng.stop()


if __name__ == "__main__":
    t_all = time.monotonic()
    test_helpers()
    test_openai_mock()
    test_claude_mock()
    if "--no-llama" not in sys.argv:
        test_llama()
    print("\n".join(failures) if failures else "all passed")
    print(f"{passed} passed, {len(failures)} failures ({time.monotonic() - t_all:.0f}s)")
    sys.exit(1 if failures else 0)
