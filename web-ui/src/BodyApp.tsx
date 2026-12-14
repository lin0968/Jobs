// 腹部螢幕（role=body）：狀態列＋底層＋對話層。畫面是快照的純函式（view/model.ts）。
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { WakeContext, useWake } from "./wake/useWake";
import { CONFIG } from "./config";
import type { AgentApi } from "./connection/useAgent";
import { useBattery, type BatteryInfo } from "./hooks/useBattery";
import { useHomeIdle } from "./hooks/useHomeIdle";
import { useClock } from "./hooks/useClock";
import type { AppId, UiAction } from "./protocol";
import { BaseLayer } from "./ui/BaseLayer";
import { ConversationLayer } from "./ui/ConversationLayer";
import { Icon } from "./ui/icons";
import { StatusBar } from "./ui/StatusBar";
import { TextInputSheet } from "./ui/TextInputSheet";
import { toAppView, uiNumber } from "./view/model";

interface Props {
  api: AgentApi;
  fixedTime?: Date;
  demoBattery?: BatteryInfo;
  overlay?: (uiLabel: string) => ReactNode;
}

export function BodyApp({ api, fixedTime, demoBattery, overlay }: Props) {
  const wake = useWake(api);
  const now = useClock(fixedTime);
  const realBattery = useBattery(!demoBattery);
  const battery = demoBattery ?? realBattery;
  // 打字模式記在這台裝置上（聽障或不方便說話的人，下次打開就是輸入列）
  const [kbOpen, setKbOpenRaw] = useState(() => CONFIG.debug || readKbPref());
  const [draft, setDraft] = useState("");
  const setKbOpen = useCallback((next: boolean | ((o: boolean) => boolean)) => {
    setKbOpenRaw((o) => {
      const v = typeof next === "function" ? next(o) : next;
      writeKbPref(v);
      return v;
    });
  }, []);
  // 接了實體鍵盤：直接打字就打開輸入列，第一個字不會掉
  useEffect(() => {
    if (kbOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing || e.key.length !== 1 || e.key === " ") return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      e.preventDefault();
      setDraft((text) => text + e.key);
      setKbOpen(true);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [kbOpen, setKbOpen]);

  const view = useMemo(() => toAppView(api.snapshot, api.link, api.offline), [api.snapshot, api.link, api.offline]);
  const { send } = api;

  const act = useCallback(
    (action: UiAction, requestId?: string | null, extra?: { app_id?: AppId }) => {
      send({
        type: "ui_action",
        action,
        ...(requestId ? { request_id: requestId } : {}),
        ...(extra?.app_id ? { app_id: extra.app_id } : {}),
      });
    },
    [send],
  );

  const label = uiNumber(view);
  const online = view.link === "online";
  const clock = view.base.kind === "standby";
  const settings = view.base.kind === "app" && view.base.app_id === "settings";
  useHomeIdle(online && view.base.kind === "home" && !view.layer && !api.media.playing, () => act("go_standby"));

  return (
    <WakeContext.Provider value={wake}>
    <main
      className={kbOpen ? "stage stage--kb" : "stage"}
      data-ui={label}
      onPointerDown={api.userGesture}
      onClick={(e) => {
        // 待機畫面包含狀態列空白與安全區，保留獨立按鈕和對話原有的行為。
        if (clock && !view.layer && !(e.target as Element).closest("button, a, form, input, [role=button]")) act("go_home");
      }}
    >
      <div className="stage__bg" aria-hidden="true" />

      <StatusBar
        now={now}
        link={view.link}
        modelOnline={view.modelOnline}
        battery={battery}
        mediaProblem={api.media.problem}
        micOn={api.media.mic === "on"}
        onBack={view.base.kind === "app" ? () => act("go_home") : undefined}
        brandLabel={clock ? "Ssun，開啟應用程式" : "Ssun，回到時鐘"}
        onBrand={() => act(clock ? "go_home" : "go_standby")}
        onSettings={settings ? undefined : () => act("open_app", null, { app_id: "settings" })}
      />

      <div className="stage__content">
        <BaseLayer
          base={view.base}
          now={now}
          weather={view.weather}
          offline={view.offline}
          cameraStream={api.media.cameraStream}
          act={(a, extra) => act(a, null, extra)}
        />
        {view.layer && <ConversationLayer layer={view.layer} act={act} speaking={api.media.playing} />}
      </div>

      {(api.media.problem || api.media.needsTap || view.offline) && (
        <div className="banner-stack" aria-live="polite">
          {view.offline && <div className="banner banner--offline">與大腦離線，正在重新連線…</div>}
          {api.media.problem && <div className="banner banner--warn">{api.media.problem}</div>}
          {api.media.needsTap && <div className="banner">點一下螢幕以啟用聲音</div>}
        </div>
      )}

      <button
        type="button"
        className="kb-fab"
        aria-expanded={kbOpen}
        onClick={() => setKbOpen((open) => !open)}
      >
        <Icon name={kbOpen ? "collapse" : "keyboard"} /> {kbOpen ? "縮小" : "打字"}
      </button>
      {kbOpen && (
        <TextInputSheet
          text={draft}
          setText={setDraft}
          listening={api.media.mic === "on" && !!view.layer && (view.layer.awaitingFollowUp || view.layer.screen.id === "listening" || view.layer.screen.id === "follow_up")}
          canSend={online}
          onSend={(text) => send({ type: "user_text", text })}
          onClose={() => setKbOpen(false)}
        />
      )}

      {CONFIG.debug && (
        <div className="debug-tag">
          {label}・{view.link}・{api.debugInfo}
        </div>
      )}

      {overlay?.(label)}
    </main>
    </WakeContext.Provider>
  );
}

const KB_PREF = "ssun.keyboard";
function readKbPref(): boolean {
  try {
    return localStorage.getItem(KB_PREF) === "1";
  } catch {
    return false;
  }
}
function writeKbPref(on: boolean) {
  try {
    localStorage.setItem(KB_PREF, on ? "1" : "0");
  } catch {
    // 私密瀏覽等情況存不了，不影響使用
  }
}
