import { useEffect, useState } from "react";

/** 每秒更新的時鐘；傳入 fixed 時固定不動（demo 用） */
export function useClock(fixed?: Date): Date {
  const [now, setNow] = useState(() => fixed ?? new Date());
  useEffect(() => {
    if (fixed) {
      setNow(fixed);
      return;
    }
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, [fixed]);
  return now;
}

export interface BatteryInfo {
  level: number;
  charging: boolean;
}

interface BatteryManagerLike extends EventTarget {
  level: number;
  charging: boolean;
}

/** Battery Status API（Chrome/Android 有，Safari 沒有 → null） */
export function useBattery(): BatteryInfo | null {
  const [info, setInfo] = useState<BatteryInfo | null>(null);
  useEffect(() => {
    const nav = navigator as Navigator & { getBattery?: () => Promise<BatteryManagerLike> };
    if (!nav.getBattery) return;
    let bm: BatteryManagerLike | undefined;
    const update = () => bm && setInfo({ level: bm.level, charging: bm.charging });
    nav.getBattery().then((b) => {
      bm = b;
      update();
      b.addEventListener("levelchange", update);
      b.addEventListener("chargingchange", update);
    });
    return () => {
      bm?.removeEventListener("levelchange", update);
      bm?.removeEventListener("chargingchange", update);
    };
  }, []);
  return info;
}

/** value 持續為 true 超過 delayMs 才回傳 true（離線寬限期等） */
export function useDelayedTrue(value: boolean, delayMs: number): boolean {
  const [out, setOut] = useState(value);
  useEffect(() => {
    if (!value) {
      setOut(false);
      return;
    }
    const t = setTimeout(() => setOut(true), delayMs);
    return () => clearTimeout(t);
  }, [value, delayMs]);
  return out;
}

export const fmtTime = (d: Date) =>
  `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;

const WEEKDAY = ["日", "一", "二", "三", "四", "五", "六"];
export const fmtDate = (d: Date) => `${d.getMonth() + 1}月${d.getDate()}日　星期${WEEKDAY[d.getDay()]}`;
