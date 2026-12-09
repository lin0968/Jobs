// 簡易能量式 VAD（voice activity detection）。純邏輯，以「每框 RMS ＋ 框長」驅動，可單元測試。
//
// 規則（對應 docs/protocol.md 的 audio_end.reason）：
// - 音量超過門檻且持續 minSpeechMs → 判定開始說話
// - 開始說話後，靜音持續 silenceMs（預設 800 ms）→ 結束，reason = "vad"
// - 開始說話後累計超過 maxMs（預設 15 s）→ 結束，reason = "timeout"（從開口起算，晚開口不會被截斷）
// - 一直沒開口超過 noSpeechMs（預設 15 s）→ 結束，reason = "timeout"
// 門檻＝max(絕對門檻, 背景噪音估計 × 倍率)。噪音估計來自開頭 calibrationMs 的校準，
// 之後只在「未說話且低於門檻」時緩慢更新（避免持續的冷氣聲被當成說話）。

export interface VadOptions {
  silenceMs: number;
  /** 一段話最長多久（從開始說話起算） */
  maxMs: number;
  /** 串流開始後一直沒開口，最多等多久 */
  noSpeechMs: number;
  minSpeechMs: number;
  /** 絕對 RMS 門檻（0..1） */
  minThreshold: number;
  /** 相對背景噪音的倍率 */
  noiseFactor: number;
  /** 串流開頭的校準時間：這段只用來估計背景噪音，不判定說話 */
  calibrationMs: number;
  /** 噪音估計上限：避免使用者一開口就說話時，把人聲當成背景噪音 */
  maxNoise: number;
}

export const DEFAULT_VAD: VadOptions = {
  // 句中停頓（「臥室燈打開。然後…」）常超過 0.8 秒，太短會把後半句切掉、在思考時沒錄到
  silenceMs: 1200,
  maxMs: 15_000,
  noSpeechMs: 15_000,
  minSpeechMs: 160,
  minThreshold: 0.012,
  noiseFactor: 3,
  calibrationMs: 200,
  maxNoise: 0.04,
};

export type VadEvent = { type: "speech_start" } | { type: "end"; reason: "vad" | "timeout" } | null;

export class EnergyVad {
  private elapsed = 0;
  /** 開始說話時的 elapsed */
  private speechAt = 0;
  private speaking = false;
  private speechRun = 0;
  private silenceRun = 0;
  private noise = 0;
  private ended = false;

  constructor(readonly opts: VadOptions = DEFAULT_VAD) {}

  get hasSpeech(): boolean {
    return this.speaking;
  }

  get threshold(): number {
    return Math.max(this.opts.minThreshold, this.noise * this.opts.noiseFactor);
  }

  /** 餵入一框；回傳此框觸發的事件（沒有則 null）。結束後不再產生事件。 */
  process(level: number, frameMs: number): VadEvent {
    if (this.ended) return null;
    const calibrating = this.elapsed < this.opts.calibrationMs;
    this.elapsed += frameMs;
    if (calibrating) {
      this.noise = Math.min(this.opts.maxNoise, this.noise === 0 ? level : this.noise * 0.7 + level * 0.3);
      return null;
    }
    const loud = level >= this.threshold;

    let event: VadEvent = null;
    if (!this.speaking) {
      if (loud) {
        this.speechRun += frameMs;
        if (this.speechRun >= this.opts.minSpeechMs) {
          this.speaking = true;
          this.speechAt = this.elapsed;
          this.silenceRun = 0;
          event = { type: "speech_start" };
        }
      } else {
        this.speechRun = 0;
        // 指數移動平均估計背景噪音
        this.noise = Math.min(this.opts.maxNoise, this.noise * 0.95 + level * 0.05);
      }
    } else if (loud) {
      this.silenceRun = 0;
    } else {
      this.silenceRun += frameMs;
      if (this.silenceRun >= this.opts.silenceMs) {
        this.ended = true;
        return { type: "end", reason: "vad" };
      }
    }

    const limit = this.speaking ? this.speechAt + this.opts.maxMs : this.opts.noSpeechMs;
    if (this.elapsed >= limit) {
      this.ended = true;
      return { type: "end", reason: "timeout" };
    }
    return event;
  }

  /** 目前的背景噪音估計 */
  get noiseLevel(): number {
    return this.noise;
  }

  /**
   * 以已知狀態開始（例如：等待模式偵測到開口後才開新串流）：
   * 沿用噪音估計、略過校準，並可直接視為「已在說話」。
   */
  prime(noise: number, speaking: boolean): void {
    this.reset();
    this.noise = Math.min(this.opts.maxNoise, noise);
    this.speaking = speaking;
    this.elapsed = this.opts.calibrationMs;
    this.speechAt = this.elapsed;
  }

  reset(): void {
    this.elapsed = 0;
    this.speechAt = 0;
    this.speaking = false;
    this.speechRun = 0;
    this.silenceRun = 0;
    this.ended = false;
    // 保留噪音估計，讓下一段更快進入狀況
  }
}
