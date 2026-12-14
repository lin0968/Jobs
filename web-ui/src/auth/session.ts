// 入口代理保留自己的 HTTP 認證，會員憑證只送往同源，不放在網址或 localStorage。
import type { AuthReply, AuthRequest } from "../protocol";
import { clearSnapshots } from "../connection/snapshotCache";

const KEY = "ssun.session.v2";
export const SESSION_ENDED = "ssun:session-ended";
let token = "";
try {
  token = sessionStorage.getItem(KEY) ?? "";
} catch { /* 停用儲存時只保留到本頁關閉 */ }

export function hasSession() {
  return token !== "";
}

function setToken(next: string) {
  token = next;
  clearSnapshots();
  try {
    if (next) sessionStorage.setItem(KEY, next);
    else sessionStorage.removeItem(KEY);
  } catch { /* 可繼續使用記憶體中的登入狀態 */ }
}

export function expireSession() {
  if (!token) return;
  setToken("");
  window.dispatchEvent(new Event(SESSION_ENDED));
}

export function openSocket(url: string) {
  const endpoint = new URL(url);
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  if (!token || endpoint.host !== location.host || endpoint.protocol !== protocol) throw new Error("連線來源不符");
  return new WebSocket(url, ["jobs-v2", "session." + token]);
}

const options: RequestInit = { mode: "same-origin", redirect: "error", cache: "no-store" };

export async function memberFetch(url: string, init: RequestInit = {}) {
  const sent = token;
  if (!sent) throw new Error("請重新登入");
  const headers = new Headers(init.headers);
  headers.set("X-Jobs-Session", sent);
  const result = await fetch(url, { ...init, ...options, headers });
  if (sent !== token) throw new Error("登入狀態已變更");
  if (result.status === 401) expireSession();
  return result;
}

export async function submitAccount(data: AuthRequest): Promise<AuthReply> {
  const res = await fetch("/api/auth", {
    ...options, method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const reply: AuthReply = await res.json();
  if (reply.type === "error") return reply;
  if (!res.ok) throw new Error("請稍後再試");
  if (reply.type === "signed_in") setToken(reply.token);
  return reply;
}

export async function getUsername() {
  const res = await memberFetch("/api/auth/session");
  const reply: AuthReply = await res.json();
  if (!res.ok || reply.type !== "session") throw new Error("無法確認登入狀態");
  return reply.username;
}

export function logout() {
  // 先啟動撤銷，再立即卸載對話和媒體。離線時也不留下本機畫面。
  void memberFetch("/api/auth/logout", { method: "POST", keepalive: true }).catch(() => {});
  expireSession();
}
