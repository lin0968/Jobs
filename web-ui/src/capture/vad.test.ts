import { describe, expect, it } from "vitest";
import { DEFAULT_VAD, EnergyVad, type VadEvent } from "./vad";

const FRAME = 40;

function run(vad: EnergyVad, pattern: [level: number, ms: number][]): VadEvent[] {
  const events: VadEvent[] = [];
  for (const [level, ms] of pattern) {
    for (let t = 0; t < ms; t += FRAME) {
      const e = vad.process(level, FRAME);
      if (e) events.push(e);
    }
  }
  return events;
}

describe("EnergyVad", () => {
  it("說話後靜音 1200ms → end(vad)", () => {
    const vad = new EnergyVad();
    const events = run(vad, [
      [0.002, 400],
      [0.2, 1000],
      [0.002, 1160],
    ]);
    expect(events).toEqual([{ type: "speech_start" }]);
    expect(vad.process(0.002, FRAME)).toEqual({ type: "end", reason: "vad" });
  });

  it("短暫停頓不會結束", () => {
    const vad = new EnergyVad();
    const events = run(vad, [
      [0.2, 600],
      [0.002, 400],
      [0.2, 600],
      [0.002, 400],
    ]);
    expect(events).toEqual([{ type: "speech_start" }]);
  });

  it("太短的雜音（< minSpeechMs）不算開始說話", () => {
    const vad = new EnergyVad();
    expect(run(vad, [[0.2, 80], [0.002, 2000]])).toEqual([]);
    expect(vad.hasSpeech).toBe(false);
  });

  it("沒說話也只等到 noSpeechMs → end(timeout)", () => {
    const vad = new EnergyVad();
    const events = run(vad, [[0.001, DEFAULT_VAD.noSpeechMs]]);
    expect(events).toEqual([{ type: "end", reason: "timeout" }]);
  });

  it("一直說話到 15 秒 → end(timeout)，結束後不再產生事件", () => {
    const vad = new EnergyVad();
    const events = run(vad, [[0.3, 16_000]]);
    expect(events).toEqual([{ type: "speech_start" }, { type: "end", reason: "timeout" }]);
    expect(vad.process(0.3, FRAME)).toBeNull();
  });

  it("晚開口不會被截斷：maxMs 從開始說話起算", () => {
    const vad = new EnergyVad();
    const events = run(vad, [
      [0.001, 12_000],
      [0.2, 5000],
    ]);
    expect(events).toEqual([{ type: "speech_start" }]);
    expect(run(vad, [[0.002, 1200]])).toEqual([{ type: "end", reason: "vad" }]);
  });

  it("背景噪音較大時門檻跟著提高", () => {
    const vad = new EnergyVad();
    run(vad, [[0.05, 2000]]);
    expect(vad.threshold).toBeGreaterThan(0.1);
    expect(vad.hasSpeech).toBe(false);
  });

  it("reset 後可重新偵測", () => {
    const vad = new EnergyVad();
    run(vad, [[0.001, DEFAULT_VAD.noSpeechMs]]);
    vad.reset();
    expect(run(vad, [[0.2, 400]])).toEqual([{ type: "speech_start" }]);
  });

  it("prime(speaking=true) 直接進入說話狀態，靜音後結束", () => {
    const vad = new EnergyVad();
    vad.prime(0.005, true);
    expect(vad.hasSpeech).toBe(true);
    const events = run(vad, [[0.002, 1200]]);
    expect(events).toEqual([{ type: "end", reason: "vad" }]);
  });
});
