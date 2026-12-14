import { rms } from "../capture/pcm";

export const SAMPLE_RATE = 16000;
export const RECORD_SECONDS = 5;
export const WAKE_ASSETS = "/wake/v1/";

export function cleanWord(value: string) {
  return value.trim().replace(/\s+/g, " ");
}

// 中文模型的輸入為聲母、帶調韻母。零聲母只需韻母。
export async function pronunciation(value: string) {
  const word = cleanWord(value);
  if (/^[\u3400-\u9fff]{2,10}$/.test(word)) {
    const { pinyin } = await import("pinyin-pro");
    const parts = pinyin(word, { type: "array", toneSandhi: false });
    if (parts.length !== word.length || parts.some((s) => /[\u3400-\u9fff]/.test(s))) {
      throw new Error("喚醒詞裡有無法辨識的讀音，請換個說法");
    }
    return parts.flatMap((s) => s.split(/^(zh|ch|sh|[bpmfdtnlgkhjqxzcsryw])/).filter(Boolean));
  }
  if (/^[a-z]+( [a-z]+){0,3}$/i.test(word) && word.length >= 2 && word.length <= 32) {
    const dict = await dictionary();
    const tokens = word.toLowerCase().split(" ").flatMap((part) => {
      const phones = dict.get(part);
      if (!phones) throw new Error("詞典裡找不到 " + part + " 的讀音，請換個單字");
      return phones.split(" ");
    });
    if (tokens.length < 3) throw new Error("英文發音太短，請多加一個單字");
    return tokens;
  }
  throw new Error("請輸入 2 至 10 個中文字，或最多 4 個英文單字（32 字元內）");
}

let words: Map<string, string> | undefined;
async function dictionary() {
  if (words) return words;
  const r = await fetch(WAKE_ASSETS + "english.gz");
  if (!r.ok || !r.body) throw new Error("無法讀取發音詞典，請稍後重試");
  const text = await new Response(r.body.pipeThrough(new DecompressionStream("gzip"))).text();
  const entries = new Map<string, string>();
  for (const row of text.trim().split("\n")) {
    const i = row.indexOf(" ");
    entries.set(row.slice(0, i), row.slice(i + 1).trim());
  }
  words = entries;
  return words;
}

// 移除頭尾長靜音，避免把空房間或單次碰撞錄成聲紋。
export function speechClip(pcm: Float32Array, enroll: boolean) {
  const step = 320;
  let peak = 0;
  const frames = [];
  for (let i = 0; i < pcm.length; i += step) {
    const level = rms(pcm.subarray(i, i + step));
    peak = Math.max(peak, level);
    frames.push(level);
  }
  const limit = Math.max(.004, peak * .08);
  const active = frames.map((level) => level > limit);
  const count = active.filter(Boolean).length;
  if (peak < .012 || count < (enroll ? 40 : 10) || (enroll && count > active.length * .98)) return null;
  const from = Math.max(0, active.indexOf(true) * step - 1600);
  const to = Math.min(pcm.length, (active.lastIndexOf(true) + 1) * step + 1600);
  const clip = new Float32Array(Math.max(SAMPLE_RATE, to - from));
  clip.set(pcm.subarray(from, to));
  return clip;
}
