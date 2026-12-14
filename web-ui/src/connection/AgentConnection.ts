// 與 agent 的 WebSocket 連線（不依賴 React）。
// 流程：連線 → 送 hello → 收 welcome（含快照）→ 之後收 ui／capture／play_audio…
// - 每 15 秒 ping；太久沒收到任何訊息就主動斷線重連
// - 斷線後以指數退避自動重連；頁面回到前景或網路恢復時立即重試
import { expireSession, getUsername, openSocket } from "../auth/session";
import { TIMING } from "../config";
import {
  PROTOCOL_VERSION,
  type AgentMessage,
  type ClientMessage,
  type HelloMessage,
  type UiSnapshot,
} from "../protocol";
import { backoffDelay } from "./backoff";

export type ConnState = "connecting" | "open" | "closed";

export interface AgentConnectionOptions {
  url: string;
  hello: () => Omit<HelloMessage, "type" | "protocol">;
  onSnapshot: (s: UiSnapshot) => void;
  onState: (s: ConnState) => void;
  /** 非 ui/welcome/pong 的訊息（capture、play_audio、stop_audio、error） */
  onMessage: (m: AgentMessage) => void;
}

export class AgentConnection {
  private ws: WebSocket | null = null;
  private attempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | undefined;
  private pingTimer: ReturnType<typeof setInterval> | undefined;
  private lastHeard = 0;
  private stopped = true;
  private welcomed = false;
  sessionId: string | null = null;
  agentVersion: string | null = null;
  /** 最近一次 ping 往返（ms） */
  rttMs: number | null = null;

  constructor(private readonly opts: AgentConnectionOptions) {}

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    window.addEventListener("online", this.retryNow);
    document.addEventListener("visibilitychange", this.onVisible);
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    window.removeEventListener("online", this.retryNow);
    document.removeEventListener("visibilitychange", this.onVisible);
    clearTimeout(this.reconnectTimer);
    clearInterval(this.pingTimer);
    const ws = this.ws;
    this.ws = null;
    ws?.close(1000, "client stop");
  }

  get isOpen(): boolean {
    return this.ws?.readyState === WebSocket.OPEN && this.welcomed;
  }

  /** 送 JSON 訊息；未連線時回傳 false（不排隊：過時的觸控動作不該延後送出） */
  send(msg: ClientMessage): boolean {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(msg));
    return true;
  }

  /** 送二進位（PCM 音訊） */
  sendBinary(data: ArrayBuffer | ArrayBufferView): boolean {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    // 背壓：緩衝超過 1 MB 表示網路卡住，丟棄音訊框而不是無限堆積
    if (ws.bufferedAmount > 1_000_000) return false;
    ws.send(data as ArrayBuffer);
    return true;
  }

  // -------------------------------------------------------------------------

  private connect(): void {
    if (this.stopped) return;
    clearTimeout(this.reconnectTimer);
    this.welcomed = false;
    this.opts.onState("connecting");

    let ws: WebSocket;
    try {
      ws = openSocket(this.opts.url);
    } catch (e) {
      console.warn("[agent] WebSocket 建立失敗", e);
      this.scheduleReconnect();
      return;
    }
    ws.binaryType = "arraybuffer";
    this.ws = ws;

    ws.onopen = () => {
      this.lastHeard = Date.now();
      const hello: HelloMessage = { type: "hello", protocol: PROTOCOL_VERSION, ...this.opts.hello() };
      ws.send(JSON.stringify(hello));
      clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => this.heartbeat(), TIMING.pingIntervalMs);
    };

    ws.onmessage = (ev) => {
      if (this.ws !== ws) return;
      this.lastHeard = Date.now();
      if (typeof ev.data !== "string") return; // agent → client 目前沒有二進位訊息
      let msg: AgentMessage;
      try {
        msg = JSON.parse(ev.data) as AgentMessage;
      } catch {
        console.warn("[agent] 無法解析訊息", ev.data);
        return;
      }
      this.handle(msg);
    };

    ws.onclose = (ev) => {
      if (this.ws !== ws) return; // 已被新的連線取代
      clearInterval(this.pingTimer);
      this.ws = null;
      this.welcomed = false;
      this.opts.onState("closed");
      // 伺服器重啟或憑證失效時，升級握手失敗也能回到登入畫面。
      if (!this.stopped) void getUsername().catch(() => {});
      if (ev.code !== 1000 || !this.stopped) this.scheduleReconnect();
    };

    ws.onerror = () => {
      /* 錯誤後一定會接著 onclose，在那裡處理重連 */
    };
  }

  private handle(msg: AgentMessage): void {
    if (msg.type === "error" && msg.code === "session_expired") return expireSession();
    switch (msg.type) {
      case "welcome":
        if (msg.protocol !== PROTOCOL_VERSION) {
          console.warn(`[agent] 協定版本不符：agent=${msg.protocol}, web-ui=${PROTOCOL_VERSION}`);
        }
        this.welcomed = true;
        this.attempt = 0;
        this.sessionId = msg.session_id;
        this.agentVersion = msg.agent_version;
        this.opts.onState("open");
        this.opts.onSnapshot(msg.ui);
        return;
      case "ui":
        this.opts.onSnapshot(msg.ui);
        return;
      case "pong":
        if (typeof msg.t === "number") this.rttMs = Math.max(0, performance.now() - msg.t);
        return;
      default:
        this.opts.onMessage(msg);
    }
  }

  private heartbeat(): void {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    if (Date.now() - this.lastHeard > TIMING.pongTimeoutMs) {
      console.warn("[agent] 心跳逾時，重新連線");
      ws.close(4000, "heartbeat timeout");
      return;
    }
    this.send({ type: "ping", t: performance.now() });
  }

  private scheduleReconnect(): void {
    if (this.stopped) return;
    clearTimeout(this.reconnectTimer);
    const delay = backoffDelay(this.attempt++);
    this.reconnectTimer = setTimeout(() => this.connect(), delay);
  }

  private readonly retryNow = () => {
    if (this.stopped || this.ws) return;
    this.attempt = 0;
    this.connect();
  };

  private readonly onVisible = () => {
    if (document.visibilityState === "visible") this.retryNow();
  };
}
