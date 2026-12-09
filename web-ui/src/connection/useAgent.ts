// React 端的 agent 連線：管理 AgentConnection 與 MediaController，提供快照、連線狀態與 send。
// demo 模式改用 demo/useDemoAgent.ts，兩者回傳相同的 AgentApi 介面。
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { TIMING, wsUrl } from "../config";
import { MediaController, type MediaState } from "../capture/MediaController";
import type { ClientMessage, Role, UiSnapshot } from "../protocol";
import type { LinkState } from "../view/model";
import { AgentConnection, type ConnState } from "./AgentConnection";
import { getDeviceId } from "./deviceId";
import { loadSnapshot, saveSnapshot } from "./snapshotCache";

export interface AgentApi {
  snapshot: UiSnapshot | null;
  link: LinkState;
  /** 斷線已超過寬限期 → 顯示離線 */
  offline: boolean;
  send(msg: ClientMessage): boolean;
  media: MediaState;
  /** 在使用者手勢中呼叫（解鎖音訊） */
  userGesture(): void;
  /** 除錯資訊 */
  debugInfo: string;
}

const NO_MEDIA: MediaState = {
  mic: "off",
  streaming: false,
  camera: "off",
  cameraStream: null,
  playing: false,
  problem: null,
  needsTap: false,
};

function capabilities() {
  const media = typeof window !== "undefined" && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;
  return {
    mic: media,
    camera: media,
    speaker: true,
    touch: typeof window !== "undefined" && ("ontouchstart" in window || navigator.maxTouchPoints > 0),
  };
}

export function useAgent(role: "body" | "face" | Role, enabled = true): AgentApi {
  const [snapshot, setSnapshot] = useState<UiSnapshot | null>(() => (enabled ? loadSnapshot(role) : null));
  const [conn, setConn] = useState<ConnState>("connecting");
  const [offline, setOffline] = useState(false);
  const connRef = useRef<AgentConnection | null>(null);

  const media = useMemo(() => {
    if (!enabled) return null;
    return new MediaController(
      {
        send: (m) => connRef.current?.send(m) ?? false,
        sendBinary: (d) => connRef.current?.sendBinary(d) ?? false,
      },
      getDeviceId(),
    );
  }, [enabled]);

  useEffect(() => {
    if (!enabled || !media) return;
    const c = new AgentConnection({
      url: wsUrl(),
      hello: () => ({
        role,
        device_id: getDeviceId(),
        capabilities: capabilities(),
        screen: { width: Math.round(window.innerWidth), height: Math.round(window.innerHeight) },
      }),
      onSnapshot: (s) => {
        setSnapshot(s);
        saveSnapshot(role, s);
      },
      onState: (s) => {
        setConn(s);
        if (s !== "open") media.disconnected();
      },
      onMessage: (m) => {
        if (m.type === "error") console.warn(`[agent] error ${m.code}: ${m.message}`);
        else media.handle(m);
      },
    });
    connRef.current = c;
    c.start();
    return () => {
      c.stop();
      connRef.current = null;
      media.dispose();
    };
  }, [enabled, media, role]);

  // 斷線超過寬限期才顯示離線，避免短暫重連造成閃爍
  // （依「是否已連上」計時，重連嘗試中 connecting/closed 的來回切換不會重設計時）
  const isOpen = conn === "open";
  useEffect(() => {
    if (isOpen) {
      setOffline(false);
      return;
    }
    const t = setTimeout(() => setOffline(true), TIMING.offlineGraceMs);
    return () => clearTimeout(t);
  }, [isOpen]);

  const mediaState = useSyncExternalStore(
    media?.subscribe ?? noopSubscribe,
    media?.getState ?? (() => NO_MEDIA),
  );

  const link: LinkState = conn === "open" ? "online" : offline ? "offline" : "connecting";
  const c = connRef.current;

  return {
    snapshot,
    link,
    offline,
    send: (m) => connRef.current?.send(m) ?? false,
    media: mediaState,
    userGesture: () => media?.userGesture(),
    debugInfo: c
      ? `session=${c.sessionId ?? "-"} agent=${c.agentVersion ?? "-"} rtt=${c.rttMs?.toFixed(0) ?? "-"}ms`
      : "",
  };
}

const noopSubscribe = () => () => undefined;
