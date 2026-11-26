// 與 core 的 WebSocket 連線：hello 握手、接收狀態、心跳、自動重連、快取快照。
import { useCallback, useEffect, useRef, useState } from "react";
import type {
  ClientMessage,
  ClientRole,
  RobotSnapshot,
  ServerMessage,
} from "@jarvis/protocol";
import { loadCachedSnapshot, saveCachedSnapshot } from "./cache";

/** 必須與 protocol/src/jarvis_protocol/models.py 的 PROTOCOL_VERSION 一致 */
export const PROTOCOL_VERSION = 1;

const PING_INTERVAL_MS = 15_000;
const MAX_BACKOFF_MS = 10_000;

export interface JarvisConnection {
  /** 最新快照；尚未連線時為快取值（可能為 null） */
  snapshot: RobotSnapshot | null;
  /** 是否已完成 hello/welcome 握手 */
  connected: boolean;
  clientId: string | null;
  lastError: string | null;
  /** 送出訊息（未連線時丟棄並回傳 false） */
  send: (msg: ClientMessage) => boolean;
}

function defaultUrl(): string {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}/ws`;
}

export function useJarvis(role: ClientRole, url: string = defaultUrl()): JarvisConnection {
  const [snapshot, setSnapshot] = useState<RobotSnapshot | null>(() => loadCachedSnapshot());
  const [connected, setConnected] = useState(false);
  const [clientId, setClientId] = useState<string | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let disposed = false;
    let retry = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let pingTimer: ReturnType<typeof setInterval> | undefined;

    // welcome 一律採用（core 重啟後 revision 會歸零）；state 只採用較新的 revision
    const applySnapshot = (s: RobotSnapshot, force = false) => {
      setSnapshot((prev) => (!force && prev && prev.revision >= s.revision ? prev : s));
      saveCachedSnapshot(s);
    };

    const connect = () => {
      if (disposed) return;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        const hello: ClientMessage = {
          type: "hello",
          role,
          protocol_version: PROTOCOL_VERSION,
          device_name: navigator.userAgent.slice(0, 80),
        };
        ws.send(JSON.stringify(hello));
      };

      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data as string) as ServerMessage;
        switch (msg.type) {
          case "welcome":
            retry = 0;
            setConnected(true);
            setClientId(msg.client_id);
            setLastError(null);
            applySnapshot(msg.snapshot, true);
            pingTimer = setInterval(() => {
              ws.send(JSON.stringify({ type: "ping", nonce: null } satisfies ClientMessage));
            }, PING_INTERVAL_MS);
            break;
          case "state":
            applySnapshot(msg.snapshot);
            break;
          case "error":
            setLastError(`${msg.code}: ${msg.message}`);
            break;
          case "pong":
            break;
        }
      };

      ws.onclose = () => {
        clearInterval(pingTimer);
        setConnected(false);
        setClientId(null);
        if (disposed) return;
        const delay = Math.min(MAX_BACKOFF_MS, 500 * 2 ** retry++);
        retryTimer = setTimeout(connect, delay);
      };
    };

    connect();
    return () => {
      disposed = true;
      clearTimeout(retryTimer);
      clearInterval(pingTimer);
      wsRef.current?.close();
    };
  }, [role, url]);

  const send = useCallback((msg: ClientMessage) => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(msg));
    return true;
  }, []);

  return { snapshot, connected, clientId, lastError, send };
}
