// 專用 Worker，推論與環形音訊緩衝都留在這個頁面內。
import { createKeywordSpotter, initKWSModule, type KeywordSpotter } from "@sherpaw/kws/core";
import { createExtractor, initSpeakerIdentificationModule } from "@sherpaw/speaker-identification";
import { loadData, loadVirtualData } from "@sherpaw/preloader";
import { SAMPLE_RATE, speechClip, WAKE_ASSETS } from "./audio";

export type WakeInput =
  | { type: "init"; tokens: string[]; speaker: boolean }
  | { type: "reset" }
  | { type: "listen" | "record"; pcm: Float32Array };

export type WakeOutput =
  | { type: "ready" | "processed" }
  | { type: "hit"; embedding?: number[] }
  | { type: "recorded"; embedding: number[] }
  | { type: "error"; message: string };

function reply(message: WakeOutput) { self.postMessage(message); }
async function asset(name: string) {
  const r = await fetch(WAKE_ASSETS + name);
  if (!r.ok) throw new Error("模型載入失敗");
  return r;
}

let kws: KeywordSpotter | undefined;
let speaker: ReturnType<typeof createExtractor> | undefined;
let windowPcm = new Float32Array(0);
let maxLength = 0;
let checking = false;

async function init(tokens: string[], needSpeaker: boolean) {
  if (tokens.length) {
    const [module, data, metadata] = await Promise.all([
      initKWSModule(), asset("zipformer.bin").then(r => r.arrayBuffer()), asset("zipformer.json").then(r => r.json()),
    ]);
    loadData({ module, data, metadata });
    kws = createKeywordSpotter(module, {
      model: { encoder: "encoder.onnx", decoder: "decoder.onnx", joiner: "joiner.onnx", tokens: "tokens.txt" },
      keywords: [{ label: "wake", matches: [{ tokens }], score: 1.5, threshold: .2 }],
    });
    maxLength = Math.round(SAMPLE_RATE * Math.min(5, Math.max(1.7, .19 * tokens.length + .55)));
    windowPcm = new Float32Array(maxLength);
  }
  if (needSpeaker) {
    const [module, data] = await Promise.all([initSpeakerIdentificationModule(), asset("campplus.bin").then(r => r.arrayBuffer())]);
    loadVirtualData({ module, virtualData: { "speaker.onnx": new Uint8Array(data) } });
    speaker = createExtractor(module, { model: "speaker.onnx" });
  }
  reply({ type: "ready" });
}

function reset() {
  kws?.reset();
  windowPcm.fill(0);
  checking = false;
}

self.onmessage = (event: MessageEvent<WakeInput>) => {
  const msg = event.data;
  if (msg.type === "init") {
    void init(msg.tokens, msg.speaker).catch(() => reply({ type: "error", message: "無法載入語音模型，請檢查網路與瀏覽器後重試" }));
    return;
  }
  try {
    if (msg.type === "reset") { reset(); return; }
    const pcm = msg.pcm;
    if (msg.type === "record") {
      const clip = speechClip(pcm, true);
      if (!clip || !speaker) return reply({ type: "error", message: "語音太短或背景音太大，請在安靜處重新錄製" });
      reply({ type: "recorded", embedding: Array.from(speaker.extract(clip, SAMPLE_RATE)) });
      return;
    }
    if (!checking && kws) {
      if (speaker) {
        windowPcm.copyWithin(0, pcm.length);
        windowPcm.set(pcm, maxLength - pcm.length);
      }
      if (kws.processAudio(pcm, SAMPLE_RATE).length) {
        checking = true;
        if (!speaker) reply({ type: "hit" });
        else {
          const clip = speechClip(windowPcm, false);
          if (clip) reply({ type: "hit", embedding: Array.from(speaker.extract(clip, SAMPLE_RATE)) });
          else reset();
        }
      }
    }
    reply({ type: "processed" });
  } catch {
    reply({ type: "error", message: "語音辨識中斷，請重試" });
  }
};
