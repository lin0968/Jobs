// 頭部螢幕（role=face）：全螢幕眼睛表情的佔位實作，由 conversation.phase 驅動。
// 選稿 PDF 不含頭部螢幕；之後由設計稿取代。點畫面＝喚醒。
import type { AgentApi } from "../connection/useAgent";
import type { Phase } from "../protocol";

export type FaceMood = "idle" | "listening" | "thinking" | "speaking" | "error" | "offline";

export function faceMood(phase: Phase | null, offline: boolean, playing: boolean): FaceMood {
  if (offline || phase === null) return "offline";
  if (playing) return "speaking";
  switch (phase) {
    case "listening":
    case "follow_up":
      return "listening";
    case "thinking":
    case "working":
    case "confirming":
      return "thinking";
    case "responding":
      return "speaking";
    case "error":
      return "error";
    default:
      return "idle";
  }
}

export function FaceApp({ api }: { api: AgentApi }) {
  const mood = faceMood(api.snapshot?.conversation.phase ?? null, api.offline, api.media.playing);
  return (
    <main
      className={`face face--${mood}`}
      onPointerDown={() => api.userGesture()}
      onClick={() => api.send({ type: "ui_action", action: "wake" })}
      aria-label={`表情：${mood}`}
    >
      <div className="face__eyes">
        <span className="face__eye" />
        <span className="face__eye" />
      </div>
      <div className="face__mouth" />
      {mood === "offline" && <div className="face__note">離線・重新連線中</div>}
      {api.media.problem && <div className="face__note face__note--warn">{api.media.problem}</div>}
    </main>
  );
}
