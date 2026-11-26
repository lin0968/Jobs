// 把目前 protocol（v1）的 RobotSnapshot 轉成對話層畫面模型。
// v1 只有 state + caption，因此只能對應到少數畫面；協定擴充後改為直接讀取 card / task / transcript。
import type { RobotSnapshot } from "@jarvis/web-shared";
import type { ConversationView } from "./types";

export function fromSnapshot(s: RobotSnapshot | null): ConversationView {
  if (!s) return { revision: 0, phase: "idle" };
  const base = { revision: s.revision };
  const caption = s.caption.trim();
  switch (s.state) {
    case "idle":
      return { ...base, phase: "idle" };
    case "sleeping":
      return { ...base, phase: "sleeping" };
    case "listening":
      return { ...base, phase: "listening", transcript: caption ? { text: caption, final: false } : undefined };
    case "thinking":
      return { ...base, phase: "thinking", transcript: caption ? { text: caption, final: true } : undefined };
    case "speaking":
      return { ...base, phase: "responding", card: { kind: "message", text: caption || "…" } };
    case "error":
      return {
        ...base,
        phase: "responding",
        card: {
          kind: "failure",
          title: caption || "發生錯誤",
          actions: [{ id: "dismiss", label: "知道了", style: "secondary" }],
        },
      };
  }
}
