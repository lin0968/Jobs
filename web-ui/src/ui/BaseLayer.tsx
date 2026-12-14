// 底層：待機（UI-02）、主畫面（UI-01）、功能頁（四大功能內頁不在本次範圍，僅佔位）。
// 底層種類來自快照 base；點擊只送語意動作，畫面切換等 agent 回推新快照。
import { WakeContext } from "../wake/useWake";
import { useContext, useEffect, useRef } from "react";
import type { AppId, BaseState, UiAction, WeatherBrief } from "../protocol";
import { fmtDate, fmtTime } from "../hooks/useClock";
import { SettingsPage } from "./SettingsPage";
import { Icon, TileArt, WeatherArt } from "./icons";

export const APPS: { id: AppId; label: string }[] = [
  { id: "camera", label: "雲監視器" },
  { id: "drive", label: "雲端硬碟" },
  { id: "docs", label: "文書處理" },
  { id: "home_butler", label: "智慧管家" },
];

interface Props {
  base: BaseState;
  now: Date;
  weather: WeatherBrief | null;
  offline: boolean;
  cameraStream: MediaStream | null;
  act: (action: UiAction, extra?: { app_id?: AppId }) => void;
}

export function BaseLayer({ base, now, weather, offline, cameraStream, act }: Props) {
  const wake = useContext(WakeContext);
  switch (base.kind) {
    case "standby":
      return (
        <section
          className="standby"
          role="button"
          tabIndex={0}
          aria-label="開啟應用程式"
          onClick={() => act("go_home")}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              act("go_home");
            }
          }}
        >
          <div className="standby__blob" aria-hidden="true" />
          <time className="standby__clock">{fmtTime(now)}</time>
          <div className="standby__date">{fmtDate(now)}</div>
          {!offline && (
            <div className="standby__hint">
              <Icon name="apps" />
              點一下開啟應用程式
            </div>
          )}
          {wake?.enabled && !offline && (
            <div className="standby-wake">
              <Icon name={wake.stage === "failed" ? "mic_off" : "mic"} />
              {wake.stage === "listening" ? "說「" + wake.prefs?.keyword + "」喚醒" :
                wake.stage === "checking" ? "正在確認喚醒" :
                wake.stage === "failed" ? "喚醒已中斷，請檢查設定" :
                wake.stage === "loading" ? "語音喚醒準備中…" : "語音喚醒已暫停"}
            </div>
          )}
          {weather && (
            <div className="glass pill standby__weather">
              <WeatherArt icon={weather.icon} />
              <span className="divider" />
              <strong>{Math.round(weather.temp_c)}°C</strong>
              <span>{weather.condition}</span>
            </div>
          )}
          {offline && <div className="offline-note">離線中・顯示上次的資料</div>}
        </section>
      );
    case "home":
      return (
        <section className="home">
          {APPS.map((a) => (
            <button
              key={a.id}
              type="button"
              className="glass home__tile"
              onClick={() => act("open_app", { app_id: a.id })}
            >
              <TileArt app={a.id} />
              <span>{a.label}</span>
            </button>
          ))}
          <button type="button" className="glass pill home__talk" onClick={() => act("wake")}>
            <Icon name="mic" />
            跟我說話
          </button>
        </section>
      );
    case "app":
      if (base.app_id === "settings") return <SettingsPage />;
      return <AppPage appId={base.app_id} cameraStream={cameraStream} onTalk={() => act("wake")} />;
  }
}

function AppPage({ appId, cameraStream, onTalk }: { appId: AppId; cameraStream: MediaStream | null; onTalk: () => void }) {
  if (appId === "camera") return <CameraPage stream={cameraStream} onTalk={onTalk} />;
  const label = APPS.find((a) => a.id === appId)?.label ?? appId;
  return (
    <section className="appview appview--empty">
      <div className="glass card appview__todo">
        <TileArt app={appId} />
        <strong>{label}</strong>
        <span>這個功能還在準備中，可以先跟我說話</span>
      </div>
      {/* 未完成的頁面也要能直接說話，不必先退回去 */}
      <button type="button" className="glass pill monitor__talk" onClick={onTalk}>
        <Icon name="mic" />
        跟我說話
      </button>
    </section>
  );
}

/** 雲監視器（UI-13 底層）：agent 開啟鏡頭擷取時顯示本機鏡頭預覽，否則顯示佔位畫面 */
function CameraPage({ stream, onTalk }: { stream: MediaStream | null; onTalk: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const v = video.current;
    if (!v) return;
    v.srcObject = stream;
    if (stream) void v.play().catch(() => undefined);
  }, [stream]);
  return (
    <section className="appview">
      <div className="monitor">
        {stream ? (
          <video ref={video} className="monitor__video" muted playsInline autoPlay />
        ) : (
          <div className="monitor__scene" aria-hidden="true">
            <i className="monitor__window" />
            <i className="monitor__lamp" />
            <i className="monitor__sofa" />
            <i className="monitor__table" />
            <span className="monitor__placeholder">
              <Icon name="camera" />
              等待監視器畫面（背景是示意圖）
            </span>
          </div>
        )}
        <span className="monitor__tag">
          {/* 還沒有畫面時不亮綠燈，免得和「連線中」互相矛盾 */}
          <i className={`dot ${stream ? "dot--green" : "dot--gray"}`} />
          客廳・{stream ? "即時監控" : "監視器"}
        </span>
        {/* 有畫面才顯示 LIVE，避免與「等待監視器畫面」互相矛盾 */}
        {stream ? (
          <span className="monitor__live">
            <i className="dot dot--red" />
            LIVE
          </span>
        ) : (
          <span className="monitor__live monitor__live--waiting">連線中</span>
        )}
        <button type="button" className="glass pill monitor__talk" onClick={onTalk}>
          <Icon name="mic" />
          跟我說話
        </button>
      </div>
    </section>
  );
}
