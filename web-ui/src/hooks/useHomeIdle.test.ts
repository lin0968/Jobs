import { afterEach, expect, it, vi } from "vitest";
import { watchIdle } from "./useHomeIdle";

afterEach(() => { vi.useRealTimers(); });

it("清單計時滿一分鐘才切換，互動可重新起算，切換後只執行一次", () => {
  vi.useFakeTimers();
  const target = new EventTarget();
  const go = vi.fn();
  watchIdle(target, go);
  for (const type of ["pointerdown", "keydown", "input", "scroll", "wheel"]) {
    vi.advanceTimersByTime(59999);
    expect(go).not.toHaveBeenCalled();
    target.dispatchEvent(new Event(type));
  }
  vi.advanceTimersByTime(59999);
  expect(go).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(go).toHaveBeenCalledOnce();
  target.dispatchEvent(new Event("pointerdown"));
  vi.advanceTimersByTime(60000);
  expect(go).toHaveBeenCalledOnce();
});

it("離開清單時可清除計時與監聽", () => {
  vi.useFakeTimers();
  const target = new EventTarget();
  const go = vi.fn();
  const cancel = watchIdle(target, go);
  vi.advanceTimersByTime(59000);
  cancel();
  target.dispatchEvent(new Event("keydown"));
  vi.advanceTimersByTime(61000);
  expect(go).not.toHaveBeenCalled();
});
