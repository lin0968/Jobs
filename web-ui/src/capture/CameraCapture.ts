// 鏡頭擷取：依間隔把影格畫到 canvas → JPEG → POST /api/frames?device_id=
// 上一張還在上傳時跳過本次，避免網路慢時堆積。
import { memberFetch } from "../auth/session";
import { httpUrl } from "../config";
import { assertMediaAvailable } from "./MicCapture";

const MAX_WIDTH = 640;
const JPEG_QUALITY = 0.7;

export class CameraCapture {
  private stream: MediaStream | null = null;
  private video: HTMLVideoElement | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private timer: ReturnType<typeof setInterval> | undefined;
  private uploading = false;
  private intervalMs = 1000;

  constructor(private readonly deviceId: string) {}

  /** 預覽用（雲監視器頁可直接顯示） */
  get mediaStream(): MediaStream | null {
    return this.stream;
  }

  async start(intervalMs: number): Promise<void> {
    this.intervalMs = Math.max(100, intervalMs);
    if (!this.stream) {
      assertMediaAvailable("鏡頭");
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      this.stream = stream;
      const video = document.createElement("video");
      video.muted = true;
      video.playsInline = true;
      video.setAttribute("playsinline", "");
      video.srcObject = stream;
      await video.play().catch(() => undefined);
      this.video = video;
      this.canvas = document.createElement("canvas");
    }
    clearInterval(this.timer);
    this.timer = setInterval(() => void this.grab(), this.intervalMs);
  }

  stop(): void {
    clearInterval(this.timer);
    this.timer = undefined;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    if (this.video) this.video.srcObject = null;
    this.video = null;
    this.canvas = null;
  }

  private async grab(): Promise<void> {
    const { video, canvas } = this;
    if (!video || !canvas || this.uploading || video.videoWidth === 0) return;
    const scale = Math.min(1, MAX_WIDTH / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const g = canvas.getContext("2d");
    if (!g) return;
    g.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", JPEG_QUALITY));
    if (!blob) return;
    this.uploading = true;
    try {
      await memberFetch(httpUrl(`/api/frames?device_id=${encodeURIComponent(this.deviceId)}`), {
        method: "POST",
        headers: { "Content-Type": "image/jpeg" },
        body: blob,
      });
    } catch (e) {
      console.warn("[camera] 影格上傳失敗", e);
    } finally {
      this.uploading = false;
    }
  }
}
