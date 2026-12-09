import { describe, expect, it } from "vitest";
import { Downsampler, floatToPcm16, Framer, rms } from "./pcm";

describe("Downsampler", () => {
  it("48k → 16k：長度為 1/3，常數訊號保持不變", () => {
    const d = new Downsampler(48_000);
    const out = d.push(new Float32Array(480).fill(0.5));
    expect(out.length).toBe(160);
    for (const v of out) expect(v).toBeCloseTo(0.5, 6);
  });

  it("分段輸入與一次輸入結果相同（跨片段無接縫）", () => {
    const input = Float32Array.from({ length: 4410 }, (_, i) => Math.sin(i / 7));
    const whole = new Downsampler(44_100).push(input);
    const d = new Downsampler(44_100);
    const parts: number[] = [];
    for (let i = 0; i < input.length; i += 128) parts.push(...d.push(input.subarray(i, i + 128)));
    expect(parts.length).toBe(whole.length);
    parts.forEach((v, i) => expect(v).toBeCloseTo(whole[i], 5));
  });

  it("44.1k 的 1 秒約得 16000 樣本", () => {
    const d = new Downsampler(44_100);
    let n = 0;
    for (let i = 0; i < 44_100; i += 128) n += d.push(new Float32Array(Math.min(128, 44_100 - i))).length;
    expect(Math.abs(n - 16_000)).toBeLessThanOrEqual(1);
  });

  it("取樣率相同時直接複製", () => {
    const d = new Downsampler(16_000);
    const x = Float32Array.from([0.1, 0.2]);
    const y = d.push(x);
    expect(Array.from(y)).toEqual(Array.from(x));
    expect(y).not.toBe(x);
  });

  it("拒絕非正取樣率", () => {
    expect(() => new Downsampler(0)).toThrow();
  });
});

describe("floatToPcm16", () => {
  it("轉換並截斷到 int16 範圍", () => {
    expect(Array.from(floatToPcm16(Float32Array.from([0, 1, -1, 2, -2, 0.5])))).toEqual([
      0, 32767, -32768, 32767, -32768, 16384,
    ]);
  });
});

describe("rms / Framer", () => {
  it("rms", () => {
    expect(rms(new Float32Array(0))).toBe(0);
    expect(rms(Float32Array.from([0.5, -0.5]))).toBeCloseTo(0.5);
  });

  it("Framer 切成固定長度並保留餘數", () => {
    const f = new Framer(4);
    expect(f.push(new Float32Array(6)).length).toBe(1);
    expect(f.push(new Float32Array(3)).length).toBe(1);
    expect(f.flush().length).toBe(1);
  });
});
