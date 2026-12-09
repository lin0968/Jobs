// 執行期設定：由網址參數決定。
//   ?role=body|face     角色（預設 body；face 為頭部螢幕）
//   ?demo=1             demo 模式：不連 agent，用假快照展示（也可 ?demo=ui-09 直接跳到某畫面）
//   ?debug=1            顯示文字輸入框與除錯資訊
//   ?agent=host:port    指定 agent 位址（預設與網頁同源；開發時由 Vite 代理）
//   ?clock=live         demo 模式下使用真實時間（預設固定 09:41，方便對照選稿）
import type { Role } from "./protocol";

const params = new URLSearchParams(typeof location === "undefined" ? "" : location.search);

function parseRole(v: string | null): Role {
  return v === "face" || v === "debug" ? v : "body";
}

const demoParam = params.get("demo");

export const CONFIG = {
  role: parseRole(params.get("role")),
  demo: demoParam !== null && demoParam !== "0",
  /** ?demo=ui-09 → 初始畫面 */
  demoScreen: demoParam && demoParam !== "1" ? demoParam : null,
  debug: params.get("debug") === "1",
  agentHost: params.get("agent"),
  liveClock: params.get("clock") === "live",
} as const;

/** 時間參數（ms） */
export const TIMING = {
  pingIntervalMs: 15_000,
  /** 多久沒收到 pong 視為斷線 */
  pongTimeoutMs: 35_000,
  /** 斷線超過此時間才顯示離線，避免閃爍 */
  offlineGraceMs: 3_000,
  /** 預設鏡頭影格間隔 */
  defaultCameraIntervalMs: 1_000,
} as const;

/** WebSocket 位址：預設同源 /ws（https → wss） */
export function wsUrl(): string {
  const secure = location.protocol === "https:";
  const host = CONFIG.agentHost ?? location.host;
  return `${secure ? "wss" : "ws"}://${host}/ws`;
}

/** HTTP 位址：agent 回傳的相對路徑（/api/...）轉成完整網址 */
export function httpUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  const base = CONFIG.agentHost ? `${location.protocol}//${CONFIG.agentHost}` : location.origin;
  return new URL(path, base).toString();
}
