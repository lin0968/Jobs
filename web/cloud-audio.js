// 小賈維斯雲端版的音訊：麥克風 → 16 kHz Int16 封包（AudioWorklet），伺服器送來的朗讀段落 → 依序播放。
// 不碰畫面、不碰網路，只透過回呼和 cloud.js 溝通。window.CloudAudio = { makeDownsampler, Capture, Player, WORKLET_SRC }
(() => {
  'use strict';

  // ── 降取樣：先用 FIR 低通（Hamming 視窗 sinc，截止 7 kHz）濾掉 8 kHz 以上，再線性內插取 16 kHz 的點 ──
  // 44.1k、48k 或其他取樣率都適用。純函式：主執行緒可以直接拿來測，AudioWorklet 裡也用同一份程式碼。
  function makeDownsampler(inRate, outRate) {
    outRate = outRate || 16000;
    const step = inRate / outRate;
    let taps;
    if (step <= 1.0001) {
      taps = new Float64Array([1]);
    } else {
      const fc = Math.min(7000, 0.4375 * outRate) / inRate;       // 截止頻率（每樣本週期數）
      const trans = (0.125 * outRate) / inRate;                   // 過渡帶寬 2 kHz：8 kHz 以上衰減 50 dB 以上
      let n = Math.ceil(3.3 / trans);
      if (n % 2 === 0) n += 1;
      taps = new Float64Array(n);
      const m = (n - 1) / 2;
      let sum = 0;
      for (let i = 0; i < n; i++) {
        const k = i - m;
        const sinc = k === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * k) / (Math.PI * k);
        const w = 0.54 - 0.46 * Math.cos((2 * Math.PI * i) / (n - 1));
        taps[i] = sinc * w;
        sum += taps[i];
      }
      for (let i = 0; i < n; i++) taps[i] /= sum;                 // 直流增益 = 1
    }
    const N = taps.length;
    const hist = new Float64Array(2 * N);   // 環狀緩衝寫兩份，hist[w..w+N-1] 永遠是連續的一段
    let w = 0;
    let t = 0;        // 下一個輸出點相對於目前輸入樣本的位置（輸入樣本為單位）
    let prev = 0;     // 前一個濾波後的樣本
    return {
      inRate, outRate, taps: N,
      // input：Float32Array；emit(v)：每產生一個 16 kHz 樣本呼叫一次（-1～1 的浮點數）
      process(input, emit) {
        for (let i = 0; i < input.length; i++) {
          const x = input[i];
          hist[w] = x;
          hist[w + N] = x;
          w = w + 1 === N ? 0 : w + 1;
          let y = 0;
          for (let k = 0; k < N; k++) y += taps[k] * hist[w + k];
          while (t <= 0) { emit(prev + (y - prev) * (t + 1)); t += step; }
          t -= 1;
          prev = y;
        }
      },
    };
  }

  // AudioWorklet 模組（用 Blob 載入）：混成單聲道 → 降到 16 kHz → Int16 小端序，湊滿 1600 個樣本（100 ms）
  // 就把「0x01 + PCM」整包 ArrayBuffer 轉移給主執行緒直接送出；另外每 50 ms 回報一次 RMS 音量。
  const WORKLET_SRC = `
const makeDownsampler = ${makeDownsampler.toString()};
class LcMic extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const o = (options && options.processorOptions) || {};
    this.frameLen = o.frame || 1600;
    this.ds = makeDownsampler(sampleRate, o.outRate || 16000);
    this.silence = new Float32Array(128);
    this.mix = new Float32Array(128);
    this.lvSum = 0; this.lvN = 0; this.lvEvery = Math.round(sampleRate / 20);
    this.newFrame();
    this.emit = (v) => {
      const s = v > 1 ? 1 : v < -1 ? -1 : v;
      this.view.setInt16(1 + 2 * this.pos, Math.round(s < 0 ? s * 32768 : s * 32767), true);
      if (++this.pos >= this.frameLen) {
        this.port.postMessage(this.buf, [this.buf]);
        this.newFrame();
      }
    };
  }
  newFrame() {
    this.buf = new ArrayBuffer(1 + 2 * this.frameLen);
    this.view = new DataView(this.buf);
    this.view.setUint8(0, 1);
    this.pos = 0;
  }
  process(inputs) {
    const inp = inputs[0];
    let mono;
    if (!inp || inp.length === 0) {
      mono = this.silence;                       // 沒有輸入（裝置被拔掉等）：照送靜音，伺服器靠樣本數計時
    } else if (inp.length === 1) {
      mono = inp[0];
    } else {
      const n = inp[0].length;
      if (this.mix.length !== n) this.mix = new Float32Array(n);
      for (let i = 0; i < n; i++) {
        let s = 0;
        for (let c = 0; c < inp.length; c++) s += inp[c][i];
        this.mix[i] = s / inp.length;
      }
      mono = this.mix;
    }
    this.ds.process(mono, this.emit);
    for (let i = 0; i < mono.length; i++) this.lvSum += mono[i] * mono[i];
    this.lvN += mono.length;
    if (this.lvN >= this.lvEvery) {
      this.port.postMessage(Math.sqrt(this.lvSum / this.lvN));
      this.lvSum = 0; this.lvN = 0;
    }
    return true;
  }
}
registerProcessor('lc-mic', LcMic);
`;

  const loaded = new WeakSet();     // 已載入 worklet 模組的 AudioContext
  async function loadWorklet(ctx) {
    if (loaded.has(ctx)) return;
    const url = URL.createObjectURL(new Blob([WORKLET_SRC], { type: 'application/javascript' }));
    try { await ctx.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
    loaded.add(ctx);
  }

  // ── 收音：MediaStream → worklet → onFrame(ArrayBuffer 0x01 封包)、onLevel(rms) ──
  class Capture {
    constructor({ onFrame, onLevel } = {}) {
      this.onFrame = onFrame || (() => {});
      this.onLevel = onLevel || (() => {});
      this.src = null; this.node = null; this.sink = null;
    }
    get running() { return !!this.node; }
    async start(ctx, stream, { frame = 1600, outRate = 16000 } = {}) {
      this.stop();
      await loadWorklet(ctx);
      this.src = ctx.createMediaStreamSource(stream);
      this.node = new AudioWorkletNode(ctx, 'lc-mic', {
        numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1],
        channelCount: 1, channelCountMode: 'explicit', channelInterpretation: 'speakers',
        processorOptions: { frame, outRate },
      });
      this.node.port.onmessage = (e) => {
        if (typeof e.data === 'number') this.onLevel(e.data);
        else this.onFrame(e.data);
      };
      // 接到一個音量 0 的節點再到輸出端，確保瀏覽器會持續呼叫 process()
      this.sink = ctx.createGain();
      this.sink.gain.value = 0;
      this.src.connect(this.node);
      this.node.connect(this.sink);
      this.sink.connect(ctx.destination);
    }
    stop() {
      for (const n of [this.src, this.node, this.sink]) { try { n && n.disconnect(); } catch (e) { /* 已斷開 */ } }
      if (this.node) this.node.port.onmessage = null;
      this.src = this.node = this.sink = null;
    }
  }

  // ── 播放：0x10 段落依序接續播放 ──
  // onPlayed(id)：該段實際開始發聲時；onIdle(lastId)：佇列播完時。stop() 立刻清空，被清掉的段落不會觸發 onIdle。
  class Player {
    constructor(ctx, output, { onPlayed, onIdle } = {}) {
      this.ctx = ctx;
      this.out = output;
      this.onPlayed = onPlayed || (() => {});
      this.onIdle = onIdle || (() => {});
      this.active = [];
      this.endAt = 0;
      this.gen = 0;
    }
    get busy() { return this.active.length > 0; }
    enqueue(id, rate, pcm) {
      const ctx = this.ctx;
      if (ctx.state !== 'running' || !pcm.length) {
        // 沒辦法播（音訊還沒解鎖、被系統暫停）或空段落：照樣回報，免得伺服器一直等
        if (ctx.state === 'suspended') ctx.resume().catch(() => {});
        const gen = this.gen;
        setTimeout(() => {
          if (gen !== this.gen) return;
          this.onPlayed(id);
          if (!this.active.length) this.onIdle(id);
        }, 0);
        return;
      }
      const buf = ctx.createBuffer(1, pcm.length, rate);
      const ch = buf.getChannelData(0);
      for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.connect(this.out);
      const now = ctx.currentTime;
      const start = Math.max(now + 0.03, this.endAt);
      this.endAt = start + buf.duration;
      const item = { id, src, timer: 0 };
      const lead = Math.max(0, (start - now + (ctx.outputLatency || ctx.baseLatency || 0)) * 1000);
      item.timer = setTimeout(() => this.onPlayed(id), lead);
      src.onended = () => {
        const i = this.active.indexOf(item);
        if (i >= 0) this.active.splice(i, 1);
        try { src.disconnect(); } catch (e) { /* 已斷開 */ }
        if (!this.active.length) { this.endAt = 0; this.onIdle(id); }
      };
      src.start(start);
      this.active.push(item);
    }
    stop() {
      this.gen++;
      for (const it of this.active) {
        clearTimeout(it.timer);
        it.src.onended = null;
        try { it.src.stop(); } catch (e) { /* 還沒開始也沒關係 */ }
        try { it.src.disconnect(); } catch (e) { /* 已斷開 */ }
      }
      this.active = [];
      this.endAt = 0;
    }
  }

  window.CloudAudio = { makeDownsampler, Capture, Player, WORKLET_SRC, loadWorklet };
})();
