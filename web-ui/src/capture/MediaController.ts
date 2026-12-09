// 依 agent 指令開關麥克風／鏡頭、上傳音訊、播放 TTS。
//
// 音訊上傳規則（docs/protocol.md §2）：
//   audio_start → 二進位 PCM（s16le, 16 kHz, mono, 每框 40 ms）→ audio_end(reason)
// - capture{mic:true} 時立即開始第一段串流（使用者通常是剛喚醒、正要開口）
// - 客戶端 VAD：開口後靜音 800 ms → audio_end("vad")；單段最長 15 s → audio_end("timeout")
// - 一段結束後若麥克風仍開著（agent 尚未關），進入等待：偵測到開口才開下一段，並補上 300 ms 前導音
// - capture{mic:false} 或斷線 → 進行中的串流送 audio_end("manual") 並關閉麥克風
import { TIMING } from "../config";
import { newStreamId } from "../connection/deviceId";
import type { AgentMessage, AudioEndReason, CaptureMessage, ClientMessage } from "../protocol";
import { AudioPlayer } from "./AudioPlayer";
import { CameraCapture } from "./CameraCapture";
import { describeMediaError, MicCapture } from "./MicCapture";
import { floatToPcm16, Framer, rms, TARGET_SAMPLE_RATE } from "./pcm";
import { DEFAULT_VAD, EnergyVad } from "./vad";

const FRAME_SAMPLES = 640; // 40 ms
const FRAME_MS = (FRAME_SAMPLES / TARGET_SAMPLE_RATE) * 1000;
const PREROLL_FRAMES = 8; // 約 320 ms

export interface MediaState {
  mic: "off" | "starting" | "on";
  /** 正在上傳的語音串流 */
  streaming: boolean;
  camera: "off" | "starting" | "on";
  cameraStream: MediaStream | null;
  playing: boolean;
  /** 給使用者看的裝置問題（HTTPS、權限…）；null 表示正常 */
  problem: string | null;
  /** 自動播放被擋，需要點一下螢幕 */
  needsTap: boolean;
}

export interface MediaTransport {
  send(msg: ClientMessage): boolean;
  sendBinary(data: ArrayBuffer | ArrayBufferView): boolean;
}

const INITIAL: MediaState = {
  mic: "off",
  streaming: false,
  camera: "off",
  cameraStream: null,
  playing: false,
  problem: null,
  needsTap: false,
};

export class MediaController {
  private state: MediaState = INITIAL;
  private readonly listeners = new Set<() => void>();

  private readonly mic: MicCapture;
  private readonly camera: CameraCapture;
  private readonly player: AudioPlayer;

  private framer = new Framer(FRAME_SAMPLES);
  private vad = new EnergyVad();
  private streamId: string | null = null;
  private preroll: Int16Array[] = [];
  /** 麥克風目標狀態（agent 最後一次 capture 指令） */
  private wantMic = false;
  private wantCamera = false;
  private cameraIntervalMs: number = TIMING.defaultCameraIntervalMs;

  constructor(
    private readonly transport: MediaTransport,
    deviceId: string,
  ) {
    this.mic = new MicCapture((s) => this.onSamples(s));
    this.camera = new CameraCapture(deviceId);
    this.player = new AudioPlayer(
      (id) => this.transport.send({ type: "playback_done", utterance_id: id }),
      (playing) => this.set({ playing }),
      () => this.set({ needsTap: true }),
    );
  }

  // ---- 外部 API ------------------------------------------------------------

  getState = (): MediaState => this.state;

  subscribe = (fn: () => void): (() => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  /** 處理 agent 的 capture／play_audio／stop_audio */
  handle(msg: AgentMessage): void {
    switch (msg.type) {
      case "capture":
        void this.applyCapture(msg);
        return;
      case "play_audio":
        this.player.enqueue(msg.utterance_id, msg.url);
        return;
      case "stop_audio":
        this.player.stop();
        return;
      default:
        return;
    }
  }

  /** 使用者觸控時呼叫：解鎖自動播放 */
  userGesture(): void {
    this.player.unlock();
    if (this.state.needsTap) this.set({ needsTap: false });
  }

  /** 與 agent 斷線：一切停止（重連後 agent 會重新下 capture） */
  disconnected(): void {
    this.wantMic = false;
    this.wantCamera = false;
    this.stopMic("manual");
    this.stopCamera();
    this.player.stop();
  }

  /** 卸載時呼叫；保留 listeners，讓 React StrictMode 重新掛載後可沿用同一個實例 */
  dispose(): void {
    this.disconnected();
  }

  // ---- 內部 ----------------------------------------------------------------

  private set(patch: Partial<MediaState>): void {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((l) => l());
  }

  private async applyCapture(msg: CaptureMessage): Promise<void> {
    this.wantMic = msg.mic;
    this.wantCamera = msg.camera;
    if (msg.camera_interval_ms) this.cameraIntervalMs = msg.camera_interval_ms;

    if (msg.mic) await this.startMic();
    else this.stopMic("manual");

    if (msg.camera) await this.startCamera();
    else this.stopCamera();
  }

  private async startMic(): Promise<void> {
    if (this.mic.running || this.state.mic === "starting") return;
    this.set({ mic: "starting" });
    try {
      await this.mic.start();
    } catch (e) {
      this.set({ mic: "off", problem: describeMediaError(e, "麥克風") });
      return;
    }
    if (!this.wantMic) {
      // 開啟期間 agent 已經關掉
      this.mic.stop();
      this.set({ mic: "off" });
      return;
    }
    this.framer = new Framer(FRAME_SAMPLES);
    this.preroll = [];
    this.set({ mic: "on", problem: null });
    this.beginStream(false);
  }

  private stopMic(reason: AudioEndReason): void {
    if (this.streamId) this.endStream(reason);
    if (this.mic.running) this.mic.stop();
    setLevel(0);
    if (this.state.mic !== "off") this.set({ mic: "off" });
  }

  private beginStream(alreadySpeaking: boolean): void {
    const id = newStreamId();
    const ok = this.transport.send({
      type: "audio_start",
      stream_id: id,
      sample_rate: TARGET_SAMPLE_RATE,
      channels: 1,
      encoding: "pcm_s16le",
    });
    if (!ok) return;
    this.streamId = id;
    if (alreadySpeaking) {
      // 等待模式偵測到開口：沿用噪音估計，並補送前導音
      const noise = this.vad.noiseLevel;
      this.vad = new EnergyVad(DEFAULT_VAD);
      this.vad.prime(noise, true);
      for (const f of this.preroll) this.transport.sendBinary(f);
    } else {
      // 開麥克風就開始的串流：等多久開口由 agent 決定（listen_timeout／follow_up_timeout 到了會關麥克風），
      // 這裡不自行逾時，避免想一下才開口的人被提早結束
      this.vad = new EnergyVad({ ...DEFAULT_VAD, noSpeechMs: Number.POSITIVE_INFINITY });
    }
    this.preroll = [];
    this.set({ streaming: true });
  }

  private endStream(reason: AudioEndReason): void {
    const id = this.streamId;
    if (!id) return;
    this.streamId = null;
    this.transport.send({ type: "audio_end", stream_id: id, reason });
    // 下一段以等待模式偵測開口（不限時）
    const noise = this.vad.noiseLevel;
    this.vad = new EnergyVad({ ...DEFAULT_VAD, noSpeechMs: Number.POSITIVE_INFINITY });
    this.vad.prime(noise, false);
    this.set({ streaming: false });
  }

  private onSamples(samples: Float32Array): void {
    for (const frame of this.framer.push(samples)) {
      const level = rms(frame);
      setLevel(level);
      const pcm = floatToPcm16(frame);
      const event = this.vad.process(level, FRAME_MS);

      if (this.streamId) {
        this.transport.sendBinary(pcm);
        if (event?.type === "end") this.endStream(event.reason);
      } else {
        this.preroll.push(pcm);
        if (this.preroll.length > PREROLL_FRAMES) this.preroll.shift();
        if (event?.type === "speech_start" && this.wantMic) this.beginStream(true);
      }
    }
  }

  private async startCamera(): Promise<void> {
    if (this.state.camera === "starting") return;
    if (this.state.camera === "on") {
      await this.camera.start(this.cameraIntervalMs); // 更新間隔
      return;
    }
    this.set({ camera: "starting" });
    try {
      await this.camera.start(this.cameraIntervalMs);
    } catch (e) {
      this.set({ camera: "off", problem: describeMediaError(e, "鏡頭") });
      return;
    }
    if (!this.wantCamera) {
      this.camera.stop();
      this.set({ camera: "off" });
      return;
    }
    this.set({ camera: "on", cameraStream: this.camera.mediaStream, problem: null });
  }

  private stopCamera(): void {
    this.camera.stop();
    if (this.state.camera !== "off" || this.state.cameraStream) this.set({ camera: "off", cameraStream: null });
  }
}

/** 麥克風音量寫到 CSS 變數 --mic-level（0..1），光球直接讀取，不觸發 React 重繪 */
let lastLevel = -1;
function setLevel(level: number): void {
  // 語音 RMS 多在 0.01–0.3，取對數壓縮到 0..1
  const v = level <= 0 ? 0 : Math.max(0, Math.min(1, (Math.log10(level) + 2.2) / 1.8));
  const q = Math.round(v * 20) / 20;
  if (q === lastLevel) return;
  lastLevel = q;
  document.documentElement.style.setProperty("--mic-level", String(q));
}
