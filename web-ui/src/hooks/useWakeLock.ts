import { useEffect } from "react";

interface WakeLockSentinelLike extends EventTarget {
  release(): Promise<void>;
}

/** 螢幕常亮（Screen Wake Lock API）；切回前景時重新取得。不支援的瀏覽器靜默略過。 */
export function useWakeLock(enabled = true): void {
  useEffect(() => {
    if (!enabled) return;
    const wl = (navigator as Navigator & { wakeLock?: { request(t: "screen"): Promise<WakeLockSentinelLike> } })
      .wakeLock;
    if (!wl) return;
    let sentinel: WakeLockSentinelLike | null = null;
    let alive = true;
    const acquire = async () => {
      if (!alive || document.visibilityState !== "visible" || sentinel) return;
      try {
        sentinel = await wl.request("screen");
        sentinel.addEventListener("release", () => {
          sentinel = null;
        });
      } catch {
        /* 省電模式或未經使用者互動：下次觸控或切回前景再試 */
      }
    };
    void acquire();
    document.addEventListener("visibilitychange", acquire);
    document.addEventListener("pointerdown", acquire);
    return () => {
      alive = false;
      document.removeEventListener("visibilitychange", acquire);
      document.removeEventListener("pointerdown", acquire);
      void sentinel?.release().catch(() => undefined);
    };
  }, [enabled]);
}
