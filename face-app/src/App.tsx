// 臉部：依 core 廣播的狀態/表情顯示臉。目前為 CSS 佔位表情，之後替換為正式動畫。
import { useJarvis, useWakeLock, type Emotion, type RobotState } from "@jarvis/web-shared";

type Look = { eye: string; mouth: string };

const LOOKS: Record<Emotion, Look> = {
  neutral: { eye: "eye", mouth: "mouth flat" },
  happy: { eye: "eye happy", mouth: "mouth smile" },
  sad: { eye: "eye sad", mouth: "mouth frown" },
  surprised: { eye: "eye wide", mouth: "mouth o" },
  angry: { eye: "eye angry", mouth: "mouth flat" },
  sleepy: { eye: "eye closed", mouth: "mouth flat" },
  thinking: { eye: "eye side", mouth: "mouth flat" },
  confused: { eye: "eye side", mouth: "mouth wavy" },
};

export default function App() {
  const { snapshot, connected } = useJarvis("face");
  useWakeLock();

  // 與 core 斷線 → 顯示「離線」臉（前端自行判斷）
  const state: RobotState | "offline" = connected ? (snapshot?.state ?? "idle") : "offline";
  const emotion: Emotion = connected ? (snapshot?.emotion ?? "neutral") : "sleepy";
  const look = LOOKS[emotion];

  return (
    <main className={`face state-${state}`}>
      <div className="eyes">
        <div className={look.eye} />
        <div className={look.eye} />
      </div>
      <div className={look.mouth} />
      {connected && snapshot?.caption && <p className="caption">{snapshot.caption}</p>}
      {!connected && <p className="offline">離線中…</p>}
    </main>
  );
}
