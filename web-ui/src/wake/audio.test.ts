import { describe, expect, it } from "vitest";
import { cleanWord, pronunciation, SAMPLE_RATE, speechClip } from "./audio";

describe("免持喚醒", () => {
  it("把繁體中文轉成模型使用的聲母與帶調韻母", async () => {
    expect(await pronunciation("賈維斯")).toEqual(["j", "iǎ", "w", "éi", "s", "ī"]);
    expect(await pronunciation("小助手")).toEqual(["x", "iǎo", "zh", "ù", "sh", "ǒu"]);
    expect(await pronunciation("小愛")).toEqual(["x", "iǎo", "ài"]);
    expect(cleanWord("  Hey   Jarvis  ")).toBe("Hey Jarvis");
  });

  it("拒絕空白、過短及非語音符號", async () => {
    for (const word of [" ", "賈", "hello!", "!!!!", "a b c d e", "1234"]) {
      await expect(pronunciation(word)).rejects.toThrow();
    }
  });

  it("靜音、單次碰撞與持續滿幅噪音不會註冊成聲紋", () => {
    const samples = new Float32Array(SAMPLE_RATE * 5);
    expect(speechClip(samples, true)).toBeNull();
    samples.fill(.5, 1000, 1800);
    expect(speechClip(samples, true)).toBeNull();
    samples.fill(.8);
    expect(speechClip(samples, true)).toBeNull();
  });

  it("去除頭尾長靜音，保留短喚醒詞並補足模型所需一秒", () => {
    const samples = new Float32Array(SAMPLE_RATE * 5);
    samples.fill(.25, SAMPLE_RATE, SAMPLE_RATE * 1.4);
    expect(speechClip(samples, false)).toHaveLength(SAMPLE_RATE);
    expect(speechClip(samples, true)).toBeNull();
    samples.fill(.25, SAMPLE_RATE * 2, SAMPLE_RATE * 3);
    const clip = speechClip(samples, true)!;
    expect(clip.length).toBeGreaterThanOrEqual(SAMPLE_RATE * 2);
    expect(clip.length).toBeLessThan(SAMPLE_RATE * 3);
  });
});
