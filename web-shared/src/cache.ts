// 常用資料的裝置端快取。目前只快取最新狀態快照（localStorage）；
// 之後面板資料量變大時可改用 IndexedDB，介面保持不變。
import type { RobotSnapshot } from "@jarvis/protocol";

const KEY = "jarvis:snapshot";

export function loadCachedSnapshot(): RobotSnapshot | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as RobotSnapshot) : null;
  } catch {
    return null;
  }
}

export function saveCachedSnapshot(snapshot: RobotSnapshot): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(snapshot));
  } catch {
    // 儲存空間不足或隱私模式：忽略
  }
}
