import { useEffect, useState } from "react";

export interface BatteryInfo {
  level: number; // 0..1
  charging: boolean;
}

interface BatteryManagerLike extends EventTarget {
  level: number;
  charging: boolean;
}

/** Battery Status API（Chrome／Android；Safari、Firefox 不支援 → 回傳 null，不顯示電量） */
export function useBattery(enabled = true): BatteryInfo | null {
  const [info, setInfo] = useState<BatteryInfo | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const nav = navigator as Navigator & { getBattery?: () => Promise<BatteryManagerLike> };
    if (!nav.getBattery) return;
    let bm: BatteryManagerLike | null = null;
    let alive = true;
    const update = () => bm && alive && setInfo({ level: bm.level, charging: bm.charging });
    nav
      .getBattery()
      .then((b) => {
        bm = b;
        update();
        b.addEventListener("levelchange", update);
        b.addEventListener("chargingchange", update);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
      bm?.removeEventListener("levelchange", update);
      bm?.removeEventListener("chargingchange", update);
    };
  }, [enabled]);
  return info;
}
