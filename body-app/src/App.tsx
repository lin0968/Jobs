// 身體：資訊面板 + 觸控 + 文字輸入。目前為佔位版面，之後擴充各種面板元件。
import { useEffect, useState, type FormEvent, type PointerEvent } from "react";
import { useJarvis, useWakeLock, type RobotState } from "@jarvis/web-shared";

const STATE_LABEL: Record<RobotState | "offline", string> = {
  idle: "待機",
  listening: "聆聽中",
  thinking: "思考中",
  speaking: "說話中",
  sleeping: "休眠",
  error: "錯誤",
  offline: "離線",
};

function useClock(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  return now;
}

export default function App() {
  const { snapshot, connected, send } = useJarvis("body");
  useWakeLock();
  const now = useClock();
  const [text, setText] = useState("");

  const state = connected ? (snapshot?.state ?? "idle") : "offline";

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (t && send({ type: "text_input", text: t })) setText("");
  };

  // TODO: 正式的手勢辨識（雙擊、長按、滑動）；目前只送 tap
  const onPointerUp = (e: PointerEvent<HTMLElement>) => {
    if ((e.target as HTMLElement).closest("form")) return;
    const r = e.currentTarget.getBoundingClientRect();
    send({
      type: "touch",
      gesture: "tap",
      x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
      y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
      target: (e.target as HTMLElement).dataset.target ?? null,
    });
  };

  return (
    <main className="body" onPointerUp={onPointerUp}>
      <header>
        <span className={`badge ${state}`}>{STATE_LABEL[state]}</span>
        <time>{now.toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit" })}</time>
      </header>

      <section className="panel caption" data-target="caption">
        {snapshot?.caption || <span className="muted">（尚無訊息）</span>}
      </section>

      <form onSubmit={onSubmit}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={connected ? "輸入訊息…" : "離線中，無法送出"}
          disabled={!connected}
        />
        <button disabled={!connected || !text.trim()}>送出</button>
      </form>
    </main>
  );
}
