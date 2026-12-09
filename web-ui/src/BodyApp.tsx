// 腹部螢幕（role=body）：狀態列＋底層＋對話層。畫面是快照的純函式（view/model.ts）。
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { CONFIG } from "./config";
import type { AgentApi } from "./connection/useAgent";
import { useBattery, type BatteryInfo } from "./hooks/useBattery";
import { useClock } from "./hooks/useClock";
import type { AppId, UiAction } from "./protocol";
import { BaseLayer } from "./ui/BaseLayer";
import { ConversationLayer } from "./ui/ConversationLayer";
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
  const now = useClock(fixedTime);
  const realBattery = useBattery(!demoBattery);
  const battery = demoBattery ?? realBattery;
  const [kbOpen, setKbOpen] = useState(CONFIG.debug);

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

  return (
    <main className={kbOpen ? "stage stage--kb" : "stage"} data-ui={label} onPointerDown={api.userGesture}>
      <div className="stage__bg" aria-hidden="true" />

      <StatusBar
        now={now}
        link={view.link}
        modelOnline={view.modelOnline}
        battery={battery}
        mediaProblem={api.media.problem}
        micOn={api.media.mic === "on"}
        onBack={
          view.base.kind === "app" ? () => act("go_home") : view.base.kind === "home" ? () => act("go_standby") : undefined
        }
        backLabel={view.base.kind === "home" ? "回到時鐘" : "返回主畫面"}
        onKeyboard={() => setKbOpen((o) => !o)}
        onGoHome={() => act("go_home")}
        onGoStandby={() => act("go_standby")}
        showKeyboard={CONFIG.debug}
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

      {kbOpen && <TextInputSheet canSend={online} onSend={(text) => send({ type: "user_text", text })} onClose={() => setKbOpen(false)} />}

      {CONFIG.debug && (
        <div className="debug-tag">
          {label}・{view.link}・{api.debugInfo}
        </div>
      )}

      {overlay?.(label)}
    </main>
  );
}
