// 麥克風擷取：getUserMedia → AudioWorklet（不支援時退回 ScriptProcessor）→ 16 kHz Float32 片段。
// 降頻、切框、VAD 由 MediaController 處理；本檔只負責把瀏覽器的音訊拿出來。
import { Downsampler } from "./pcm";

export class MediaUnavailableError extends Error {}

/** 回傳使用者看得懂的錯誤說明 */
export function describeMediaError(e: unknown, what: "麥克風" | "鏡頭"): string {
  if (e instanceof MediaUnavailableError) return e.message;
  const name = (e as { name?: string })?.name ?? "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return `${what}權限被拒絕，請在瀏覽器設定中允許`;
    case "NotFoundError":
    case "OverconstrainedError":
      return `找不到可用的${what}`;
    case "NotReadableError":
    case "AbortError":
      return `${what}被其他程式占用`;
    default:
      return `${what}無法啟動：${(e as Error)?.message ?? String(e)}`;
  }
}

/** getUserMedia 在非安全環境（區網 http）不存在 */
export function assertMediaAvailable(what: "麥克風" | "鏡頭"): void {
  if (typeof window === "undefined") throw new MediaUnavailableError(`${what}不可用`);
  if (!window.isSecureContext) {
    throw new MediaUnavailableError(`${what}需要 HTTPS 安全連線（或 localhost）才能使用`);
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new MediaUnavailableError(`此瀏覽器不支援${what}擷取`);
  }
}

// AudioWorklet：每累積 2048 樣本（48k 下約 43 ms）送回主執行緒一次
const WORKLET_SRC = `
class SsunTap extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(2048); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      let i = 0;
      while (i < ch.length) {
        const k = Math.min(ch.length - i, this.buf.length - this.n);
        this.buf.set(ch.subarray(i, i + k), this.n);
        this.n += k; i += k;
        if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; }
      }
    }
    return true;
  }
}
registerProcessor("ssun-tap", SsunTap);
`;

type AudioCtxCtor = typeof AudioContext;

export class MicCapture {
  private generation = 0;
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private nodes: AudioNode[] = [];
  private downsampler: Downsampler | null = null;

  /** @param onSamples 收到 16 kHz Float32 片段 */
  constructor(private readonly onSamples: (samples: Float32Array) => void) {}

  get running(): boolean {
    return this.stream !== null;
  }

  async start(): Promise<void> {
    if (this.stream) return;
    assertMediaAvailable("麥克風");
    const generation = ++this.generation;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      video: false,
    });
    if (generation !== this.generation) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    this.stream = stream;
    try {
      const Ctor: AudioCtxCtor =
        window.AudioContext ?? (window as unknown as { webkitAudioContext: AudioCtxCtor }).webkitAudioContext;
      const ctx = new Ctor();
      this.ctx = ctx;
      if (ctx.state === "suspended") await ctx.resume().catch(() => undefined);
      if (generation !== this.generation) return;
      this.downsampler = new Downsampler(ctx.sampleRate);
      const source = ctx.createMediaStreamSource(stream);
      // 接到靜音輸出，確保處理節點持續被驅動（部分瀏覽器不接 destination 不會執行）
      const mute = ctx.createGain();
      mute.gain.value = 0;
      mute.connect(ctx.destination);

      if (ctx.audioWorklet && typeof AudioWorkletNode !== "undefined") {
        const url = URL.createObjectURL(new Blob([WORKLET_SRC], { type: "application/javascript" }));
        try {
          await ctx.audioWorklet.addModule(url);
        } finally {
          URL.revokeObjectURL(url);
        }
        if (generation !== this.generation) return;
        const node = new AudioWorkletNode(ctx, "ssun-tap", { numberOfInputs: 1, numberOfOutputs: 1, channelCount: 1 });
        node.port.onmessage = (ev: MessageEvent<Float32Array>) => this.feed(ev.data);
        source.connect(node);
        node.connect(mute);
        this.nodes = [source, node, mute];
      } else {
        // 舊瀏覽器：ScriptProcessor（已棄用，但 iOS 14 以前只有它）
        const proc = ctx.createScriptProcessor(4096, 1, 1);
        proc.onaudioprocess = (ev) => this.feed(new Float32Array(ev.inputBuffer.getChannelData(0)));
        source.connect(proc);
        proc.connect(mute);
        this.nodes = [source, proc, mute];
      }
    } catch (e) {
      this.stop();
      throw e;
    }
  }

  resume(): void {
    if (this.ctx?.state === "suspended") void this.ctx.resume().catch(() => undefined);
  }

  stop(): void {
    this.generation++;
    for (const n of this.nodes) {
      try {
        n.disconnect();
      } catch {
        /* 已斷開 */
      }
    }
    this.nodes = [];
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    void this.ctx?.close().catch(() => undefined);
    this.ctx = null;
    this.downsampler = null;
  }

  private feed(chunk: Float32Array): void {
    if (!this.downsampler) return;
    const out = this.downsampler.push(chunk);
    if (out.length) this.onSamples(out);
  }
}
