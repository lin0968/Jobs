// TTS 播放：play_audio 依序排隊播放，每段播完送 playback_done；stop_audio 立即停止並清空佇列。
import { memberFetch } from "../auth/session";
import { httpUrl } from "../config";

interface Item {
  utteranceId: string;
  url: string;
}

// 44 bytes 的靜音 WAV，用來在第一次觸控時解鎖自動播放
const SILENT_WAV =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";

export class AudioPlayer {
  private readonly el: HTMLAudioElement;
  private queue: Item[] = [];
  private current: Item | null = null;
  private unlocked = false;
  private audioUrl: string | null = null;

  /**
   * @param onDone 一段播放結束（含播放失敗：避免 agent 永遠等不到）
   * @param onState 是否正在播放
   * @param onBlocked 瀏覽器擋下自動播放（需要使用者先點一下螢幕）
   */
  constructor(
    private readonly onDone: (utteranceId: string) => void,
    private readonly onState: (playing: boolean) => void,
    private readonly onBlocked: () => void,
  ) {
    this.el = new Audio();
    this.el.preload = "auto";
    this.el.addEventListener("ended", () => this.finish());
    this.el.addEventListener("error", () => {
      if (this.current) console.warn("[audio] 播放失敗", this.current.url);
      this.finish();
    });
  }

  /** 在使用者手勢中呼叫一次，解鎖 iOS／Chrome 的自動播放限制 */
  unlock(): void {
    if (this.unlocked || this.current) return;
    this.unlocked = true;
    this.el.src = SILENT_WAV;
    this.el.play().catch(() => {
      this.unlocked = false;
    });
  }

  enqueue(utteranceId: string, url: string): void {
    this.queue.push({ utteranceId, url });
    if (!this.current) this.next();
  }

  stop(): void {
    this.queue = [];
    const had = this.current !== null;
    this.current = null;
    this.el.pause();
    this.el.removeAttribute("src");
    this.el.load();
    this.releaseAudio();
    if (had) this.onState(false);
  }

  private next(): void {
    const item = this.queue.shift();
    if (!item) {
      this.current = null;
      this.onState(false);
      return;
    }
    this.current = item;
    this.onState(true);
    void this.playItem(item);
  }

  private releaseAudio() {
    if (this.audioUrl) URL.revokeObjectURL(this.audioUrl);
    this.audioUrl = null;
  }

  private async playItem(item: Item) {
    try {
      const res = await memberFetch(httpUrl(item.url));
      if (!res.ok) throw new Error("無法取得音檔");
      const blob = await res.blob();
      if (this.current !== item) return;
      this.audioUrl = URL.createObjectURL(blob);
      this.el.src = this.audioUrl;
      await this.el.play();
    } catch (e) {
      if (this.current !== item) return;
      if ((e as { name?: string })?.name === "NotAllowedError") this.onBlocked();
      else console.warn("[audio] play() 失敗", e);
      this.finish();
    }
  }

  private finish(): void {
    const item = this.current;
    if (!item) return;
    this.current = null;
    this.releaseAudio();
    this.onDone(item.utteranceId);
    this.next();
  }
}
