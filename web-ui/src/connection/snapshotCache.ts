// 最後一份 UiSnapshot 的快取（localStorage），斷線或重新開啟時先顯示。
import type { Role, UiSnapshot } from "../protocol";

const key = (role: Role) => `ssun.ui.snapshot.${role}`;

export function loadSnapshot(role: Role): UiSnapshot | null {
  try {
    const raw = localStorage.getItem(key(role));
    if (!raw) return null;
    const s = JSON.parse(raw) as UiSnapshot;
    return s && typeof s === "object" && s.base && s.conversation && s.status ? s : null;
  } catch {
    return null;
  }
}

export function saveSnapshot(role: Role, s: UiSnapshot): void {
  try {
    localStorage.setItem(key(role), JSON.stringify(s));
  } catch {
    /* 空間不足或不可用：忽略 */
  }
}
