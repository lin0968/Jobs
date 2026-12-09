import { describe, expect, it } from "vitest";
import { backoffDelay, DEFAULT_BACKOFF } from "./backoff";

const mid = () => 0.5; // 抖動中點 → 不偏移

describe("backoffDelay", () => {
  it("指數成長", () => {
    expect(backoffDelay(0, DEFAULT_BACKOFF, mid)).toBe(500);
    expect(backoffDelay(1, DEFAULT_BACKOFF, mid)).toBe(1000);
    expect(backoffDelay(2, DEFAULT_BACKOFF, mid)).toBe(2000);
    expect(backoffDelay(4, DEFAULT_BACKOFF, mid)).toBe(8000);
  });

  it("不超過上限，次數很大也不會溢位", () => {
    expect(backoffDelay(10, DEFAULT_BACKOFF, mid)).toBe(15_000);
    expect(backoffDelay(10_000, DEFAULT_BACKOFF, () => 0.999)).toBe(15_000);
  });

  it("抖動範圍 ±jitter", () => {
    expect(backoffDelay(2, DEFAULT_BACKOFF, () => 0)).toBe(1600);
    expect(backoffDelay(2, DEFAULT_BACKOFF, () => 0.9999)).toBeLessThanOrEqual(2400);
    for (let i = 0; i < 100; i++) {
      const d = backoffDelay(3, DEFAULT_BACKOFF);
      expect(d).toBeGreaterThanOrEqual(3200);
      expect(d).toBeLessThanOrEqual(4800);
    }
  });

  it("負數或小數次數視為合法輸入", () => {
    expect(backoffDelay(-3, DEFAULT_BACKOFF, mid)).toBe(500);
    expect(backoffDelay(1.9, DEFAULT_BACKOFF, mid)).toBe(1000);
  });
});
