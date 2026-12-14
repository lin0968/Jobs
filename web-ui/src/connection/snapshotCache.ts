// 最後一份 UiSnapshot 的快取（限本分頁的登入期間），斷線或重新開啟時先顯示。
import type { Role, UiSnapshot } from "../protocol";

const key = (role: Role) => `ssun.ui.snapshot.${role}`;

export function clearSnapshots() {
  for (const role of ["body", "face", "debug"] as const) {
    try {
      sessionStorage.removeItem(key(role));
      localStorage.removeItem(key(role)); // 移除舊版共用快取
    } catch { /* 儲存被停用 */ }
  }
}

export function loadSnapshot(role: Role): UiSnapshot | null {
  try {
    const raw = sessionStorage.getItem(key(role));
    if (!raw) return null;
    const s = JSON.parse(raw) as UiSnapshot;
    return s && typeof s === "object" && s.base && s.conversation && s.status ? s : null;
  } catch {
    return null;
  }
}

export function saveSnapshot(role: Role, s: UiSnapshot): void {
  try {
    sessionStorage.setItem(key(role), JSON.stringify(s));
  } catch {
    /* 空間不足或不可用：忽略 */
  }
}
