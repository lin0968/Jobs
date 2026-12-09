// 音訊處理的純函式：降頻、float→s16le、音量（RMS）。不依賴瀏覽器 API，可單元測試。

/** 協定規定的上傳格式：16 kHz、單聲道、s16le */
export const TARGET_SAMPLE_RATE = 16_000;

/**
 * 串流降頻器：把任意取樣率的 Float32 片段轉成 16 kHz。
 * 以區間平均（box filter）抗混疊，並保留跨片段的小數位置，連續呼叫不會產生接縫。
 */
export class Downsampler {
  private readonly ratio: number;
  /** 下一個輸出樣本在「輸入座標」上的起點（相對於目前片段開頭） */
  private pos = 0;
  /** 上一片段尾端尚未用完的輸入 */
  private carry: Float32Array = new Float32Array(0);

  constructor(
    readonly inputRate: number,
    readonly outputRate: number = TARGET_SAMPLE_RATE,
  ) {
    if (inputRate <= 0 || outputRate <= 0) throw new Error("sample rate must be positive");
    this.ratio = inputRate / outputRate;
  }

  /** 輸入一段 Float32 樣本，回傳可輸出的 16 kHz Float32 樣本 */
  push(chunk: Float32Array): Float32Array {
    if (this.ratio === 1) return chunk.slice();
    const input = this.carry.length ? concat(this.carry, chunk) : chunk;
    const out: number[] = [];
    let pos = this.pos;
    while (pos + this.ratio <= input.length) {
      const start = pos;
      const end = pos + this.ratio;
      const i0 = Math.floor(start);
      const i1 = Math.ceil(end);
      let sum = 0;
      let weight = 0;
      for (let i = i0; i < i1; i++) {
        const w = Math.min(i + 1, end) - Math.max(i, start);
        if (w <= 0) continue;
        sum += input[i] * w;
        weight += w;
      }
      out.push(weight > 0 ? sum / weight : 0);
      pos = end;
    }
    const keepFrom = Math.floor(pos);
    this.carry = input.slice(keepFrom);
    this.pos = pos - keepFrom;
    return Float32Array.from(out);
  }

  reset(): void {
    this.pos = 0;
    this.carry = new Float32Array(0);
  }
}

function concat(a: Float32Array, b: Float32Array): Float32Array {
  const r = new Float32Array(a.length + b.length);
  r.set(a, 0);
  r.set(b, a.length);
  return r;
}

/** Float32（-1..1）→ Int16（s16le，little-endian 由 Int16Array 在所有主流平台保證） */
export function floatToPcm16(samples: Float32Array): Int16Array {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    out[i] = s < 0 ? Math.round(s * 0x8000) : Math.round(s * 0x7fff);
  }
  return out;
}

/** 均方根音量（0..1） */
export function rms(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  return Math.sqrt(sum / samples.length);
}

/**
 * 把連續的 16 kHz 樣本切成固定長度的框（預設 40 ms = 640 樣本），剩餘的留到下次。
 */
export class Framer {
  private buf: Float32Array = new Float32Array(0);
  constructor(readonly frameSize: number = 640) {}

  push(samples: Float32Array): Float32Array[] {
    const input = this.buf.length ? concat(this.buf, samples) : samples;
    const frames: Float32Array[] = [];
    let i = 0;
    for (; i + this.frameSize <= input.length; i += this.frameSize) frames.push(input.slice(i, i + this.frameSize));
    this.buf = input.slice(i);
    return frames;
  }

  /** 取出尚未滿一框的剩餘樣本 */
  flush(): Float32Array {
    const r = this.buf;
    this.buf = new Float32Array(0);
    return r;
  }
}
