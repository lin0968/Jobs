// 裝置識別碼：第一次產生後存在 localStorage，重新整理或重連都沿用。
const KEY = "ssun.device_id";

function randomId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  // 舊版 Safari／非安全環境（http 區網）沒有 randomUUID
  return "d-" + Math.random().toString(36).slice(2) + Date.now().toString(36);
}

export function getDeviceId(): string {
  try {
    let id = localStorage.getItem(KEY);
    if (!id) {
      id = randomId();
      localStorage.setItem(KEY, id);
    }
    return id;
  } catch {
    // 私密瀏覽等情況 localStorage 不可用：本次執行期間固定
    return (memoId ??= randomId());
  }
}
let memoId: string | undefined;

export function newStreamId(): string {
  return randomId();
}
