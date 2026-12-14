import { useEffect, useRef } from "react";

// 只有應用程式清單計時。快照、時鐘、心跳更新都不算使用者操作。
export function watchIdle(target: EventTarget, onTimeout: () => void) {
  const events = ["pointerdown", "pointermove", "wheel", "scroll", "keydown", "input", "compositionupdate"];
  let timer: ReturnType<typeof setTimeout>;
  function cancel() {
    clearTimeout(timer);
    for (const event of events) target.removeEventListener(event, reset, { capture: true });
  }
  function reset() {
    clearTimeout(timer);
    timer = setTimeout(() => {
      cancel();
      onTimeout();
    }, 60_000);
  }
  for (const event of events) target.addEventListener(event, reset, { capture: true, passive: true });
  reset();
  return cancel;
}

export function useHomeIdle(enabled: boolean, onTimeout: () => void) {
  const latest = useRef(onTimeout);
  latest.current = onTimeout;
  useEffect(() => {
    if (enabled) return watchIdle(window, () => latest.current());
  }, [enabled]);
}
