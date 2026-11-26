// demo 切換面板：只在 ?demo 時出現。鍵盤 ←/→ 切換，D 顯示／隱藏面板。
import { useEffect, useState } from "react";
import { SCENARIOS } from "./fixtures";

interface Props {
  current: string;
  onSelect: (id: string) => void;
  toast: string | null;
}

export function DemoPanel({ current, onSelect, toast }: Props) {
  const [open, setOpen] = useState(true);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === "INPUT") return;
      const i = SCENARIOS.findIndex((s) => s.id === current);
      if (e.key === "ArrowRight") onSelect(SCENARIOS[(i + 1) % SCENARIOS.length].id);
      else if (e.key === "ArrowLeft") onSelect(SCENARIOS[(i - 1 + SCENARIOS.length) % SCENARIOS.length].id);
      else if (e.key.toLowerCase() === "d") setOpen((o) => !o);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, onSelect]);

  return (
    <>
      {toast && <div className="demo-toast">{toast}</div>}
      {open ? (
        <aside className="demo-panel" onClick={(e) => e.stopPropagation()}>
          <div className="demo-panel__head">
            <strong>DEMO 假資料</strong>
            <span>←/→ 切換・D 隱藏</span>
            <button onClick={() => setOpen(false)} aria-label="隱藏">
              ×
            </button>
          </div>
          <ul>
            {SCENARIOS.map((s) => (
              <li key={s.id}>
                <button className={s.id === current ? "is-active" : ""} onClick={() => onSelect(s.id)}>
                  {s.label}
                </button>
              </li>
            ))}
          </ul>
        </aside>
      ) : (
        <button className="demo-fab" onClick={() => setOpen(true)}>
          DEMO
        </button>
      )}
    </>
  );
}
