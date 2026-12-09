// demo 浮動面板：跳到 14 張選稿畫面、播放情境 A–D、查看 UI 送出的動作。給設計與多人開發對照用。
import { useState } from "react";
import { SCENARIOS, SCREENS } from "./fixtures";
import type { DemoControls } from "./useDemoAgent";

export function DemoPanel({ demo, uiLabel }: { demo: DemoControls; uiLabel: string }) {
  const [open, setOpen] = useState(true);
  const [extras, setExtras] = useState(false);

  if (!open) {
    return (
      <button type="button" className="demo-fab" onClick={() => setOpen(true)}>
        DEMO・{uiLabel}
      </button>
    );
  }

  const screens = SCREENS.filter((s) => extras || !s.extra);
  return (
    <aside className="demo-panel" onClick={(e) => e.stopPropagation()}>
      <div className="demo-panel__head">
        <strong>DEMO</strong>
        <span title="目前畫面">{uiLabel}</span>
        <button type="button" onClick={() => setOpen(false)} aria-label="收合">
          –
        </button>
      </div>

      <div className="demo-panel__section">情境（PDF p.18–21）</div>
      <div className="demo-panel__scenarios">
        {SCENARIOS.map((s) => (
          <button
            key={s.id}
            type="button"
            className={demo.scenarioId === s.id ? "is-active" : ""}
            title={s.label}
            onClick={() => (demo.scenarioId === s.id ? demo.stop() : demo.playScenario(s.id))}
          >
            {demo.scenarioId === s.id ? "■" : "▶"} {s.id}
          </button>
        ))}
      </div>
      <div className="demo-panel__note">{demo.note}</div>

      <div className="demo-panel__section">
        畫面
        <label>
          <input type="checkbox" checked={extras} onChange={(e) => setExtras(e.target.checked)} /> 補充狀態
        </label>
      </div>
      <ul>
        {screens.map((s) => (
          <li key={s.id}>
            <button
              type="button"
              className={demo.screenId === s.id ? "is-active" : ""}
              onClick={() => demo.selectScreen(s.id)}
            >
              {s.label}
            </button>
          </li>
        ))}
      </ul>

      {demo.log.length > 0 && (
        <>
          <div className="demo-panel__section">UI 送出</div>
          <ol className="demo-panel__log">
            {demo.log.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ol>
        </>
      )}
    </aside>
  );
}
