// 身體（腹部螢幕）：底層（待機／主畫面／功能頁）＋ 對話層。
// 規格：docs/ui/body-ui-spec.md。?demo 進入假資料展示模式，不需要 core。
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { useJarvis, useWakeLock } from "@jarvis/web-shared";
import { TIMING } from "./config";
import { DemoPanel } from "./demo/DemoPanel";
import { DEMO_BATTERY, DEMO_PANEL, DEMO_TIME, SCENARIOS } from "./demo/fixtures";
import { fmtTime, useBattery, useClock, useDelayedTrue } from "./hooks";
import { BaseLayer } from "./ui/BaseLayer";
import { autoCollapses, ConversationLayer, presentationFor } from "./ui/ConversationLayer";
import { StatusBar } from "./ui/StatusBar";
import { fromSnapshot } from "./view/fromSnapshot";
import type { BaseView, ConversationView, PanelData, UiAction } from "./view/types";

const params = new URLSearchParams(location.search);
const DEMO_MODE = params.has("demo");
const initialDemoId = SCENARIOS.some((s) => s.id === params.get("demo")) ? params.get("demo")! : SCENARIOS[0].id;

/** live 模式的面板資料：協定尚未定義天氣等資料，先留空 */
const LIVE_PANEL: PanelData = { weather: null };

/** demo 中按下動作後要跳去的畫面（模擬 core 的反應） */
const DEMO_NEXT: Record<UiAction["id"], string> = {
  confirm: "ui-12a",
  cancel: "ui-11",
  retry: "ui-04",
  dismiss: "ui-11",
};

export default function App() {
  const { snapshot, connected, send } = useJarvis("body");
  useWakeLock();
  const realBattery = useBattery();
  const now = useClock(DEMO_MODE ? DEMO_TIME : undefined);

  // ---- demo 狀態 ----
  const [demoId, setDemoId] = useState(initialDemoId);
  const [demoRev, setDemoRev] = useState(1);
  const [toast, setToast] = useState<string | null>(null);
  const scenario = SCENARIOS.find((s) => s.id === demoId)!;

  // ---- 底層（裝置自己的導覽） ----
  const [base, setBase] = useState<BaseView>(DEMO_MODE ? scenario.base : { kind: "standby" });

  const selectDemo = useCallback((id: string) => {
    const s = SCENARIOS.find((x) => x.id === id)!;
    setDemoId(id);
    setDemoRev((r) => r + 1);
    setBase(s.base);
    history.replaceState(null, "", `?demo=${id}`);
  }, []);

  // ---- 目前畫面模型 ----
  const view: ConversationView = useMemo(
    () => (DEMO_MODE ? { ...scenario.view, revision: demoRev } : fromSnapshot(snapshot)),
    [scenario, demoRev, snapshot],
  );
  const offlineLive = useDelayedTrue(!connected, TIMING.offlineGraceMs);
  const online = DEMO_MODE ? scenario.connected !== false : !offlineLive;
  const panel = DEMO_MODE ? DEMO_PANEL : LIVE_PANEL;
  const battery = DEMO_MODE ? DEMO_BATTERY : realBattery;

  // ---- 呈現模式與浮動條自動收起 ----
  const [collapsedRev, setCollapsedRev] = useState<number | null>(null);
  let presentation = online ? presentationFor(base, view) : "hidden";
  const collapsible = presentation === "compact" && autoCollapses(view);
  useEffect(() => {
    if (!collapsible) return;
    const t = setTimeout(() => setCollapsedRev(view.revision), TIMING.compactAutoCollapseMs);
    return () => clearTimeout(t);
  }, [collapsible, view.revision]);
  if (collapsedRev === view.revision && presentation === "compact") presentation = "hidden";

  // ---- 主畫面閒置回待機 ----
  const [lastTouch, setLastTouch] = useState(() => Date.now());
  useEffect(() => {
    if (base.kind !== "home" || presentation !== "hidden" || DEMO_MODE) return;
    const t = setTimeout(() => setBase({ kind: "standby" }), TIMING.homeIdleToStandbyMs);
    return () => clearTimeout(t);
  }, [base, presentation, lastTouch]);

  // ---- 提示訊息 ----
  const flash = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((t) => (t === msg ? null : t)), 2500);
  }, []);

  // ---- 互動 ----
  const onAction = useCallback(
    (a: UiAction) => {
      if (DEMO_MODE) {
        flash(`動作：${a.label}（正式版送 ui_action，待協定擴充）`);
        selectDemo(DEMO_NEXT[a.id]);
        return;
      }
      if (a.id === "dismiss") {
        setCollapsedRev(view.revision);
        return;
      }
      // TODO(protocol v2)：改送 { type: "ui_action", action: a.id, ref }。
      // 目前協定沒有 ui_action，暫以文字輸入送出按鈕文字，語意等同使用者口頭回答。
      send({ type: "text_input", text: a.label });
    },
    [flash, selectDemo, send, view.revision],
  );

  const openHome = () => {
    setBase({ kind: "home" });
    if (!DEMO_MODE) send({ type: "touch", gesture: "tap", x: 0.5, y: 0.5, target: "standby" });
  };

  // ---- live 模式的文字輸入（觸控備援） ----
  const [kbOpen, setKbOpen] = useState(false);
  const [text, setText] = useState("");
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (t && send({ type: "text_input", text: t })) {
      setText("");
      setKbOpen(false);
    }
  };

  return (
    <main className="stage" onPointerDown={() => setLastTouch(Date.now())}>
      <div className="stage__bg" aria-hidden="true" />

      <StatusBar
        now={now}
        online={online}
        battery={battery}
        onBack={base.kind === "app" ? () => setBase({ kind: "home" }) : undefined}
        onKeyboard={DEMO_MODE ? undefined : () => setKbOpen((o) => !o)}
        onSettings={() => flash("設定頁尚未實作")}
      />

      <div className="stage__content">
        <BaseLayer
          base={base}
          now={now}
          panel={panel}
          online={online}
          onOpenHome={openHome}
          onOpenApp={(app) => setBase({ kind: "app", app })}
        />
        {presentation !== "hidden" && (
          <ConversationLayer view={view} presentation={presentation} onAction={onAction} />
        )}
      </div>

      {view.phase === "sleeping" && online && (
        <div className="sleep" onClick={openHome}>
          <time>{fmtTime(now)}</time>
        </div>
      )}

      {kbOpen && (
        <form className="glass kb-sheet" onSubmit={onSubmit}>
          <input
            autoFocus
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={connected ? "輸入訊息…" : "離線中，無法送出"}
            disabled={!connected}
          />
          <button disabled={!connected || !text.trim()}>送出</button>
        </form>
      )}

      {DEMO_MODE ? (
        <DemoPanel current={demoId} onSelect={selectDemo} toast={toast} />
      ) : (
        toast && <div className="demo-toast">{toast}</div>
      )}
    </main>
  );
}
