// 底層：待機（UI-02）、主畫面（UI-01）、功能頁（本規格不含內容，僅佔位）。
import type { AppId, BaseView, PanelData } from "../view/types";
import { fmtDate, fmtTime } from "../hooks";
import { TileArt, WeatherArt } from "./Icon";

const APPS: { id: AppId; label: string }[] = [
  { id: "monitor", label: "雲監視器" },
  { id: "drive", label: "雲端硬碟" },
  { id: "docs", label: "文書處理" },
  { id: "butler", label: "智慧管家" },
];

interface Props {
  base: BaseView;
  now: Date;
  panel: PanelData;
  online: boolean;
  onOpenHome: () => void;
  onOpenApp: (app: AppId) => void;
}

export function BaseLayer({ base, now, panel, online, onOpenHome, onOpenApp }: Props) {
  switch (base.kind) {
    case "standby":
      return (
        <section className="standby" onClick={onOpenHome} data-target="standby">
          <div className="standby__blob" />
          <time className="standby__clock">{fmtTime(now)}</time>
          <div className="standby__date">{fmtDate(now)}</div>
          {panel.weather && (
            <div className="glass pill standby__weather">
              <WeatherArt visual={panel.weather.visual} />
              <span className="divider" />
              <strong>{panel.weather.temp}</strong>
              <span>{panel.weather.text}</span>
            </div>
          )}
          {!online && <div className="standby__offline">離線中，顯示的是上次的資料</div>}
        </section>
      );
    case "home":
      return (
        <section className="home">
          {APPS.map((a) => (
            <button key={a.id} className="glass home__tile" onClick={() => onOpenApp(a.id)} data-target={`app:${a.id}`}>
              <TileArt app={a.id} />
              <span>{a.label}</span>
            </button>
          ))}
        </section>
      );
    case "app":
      return <AppView app={base.app} />;
  }
}

function AppView({ app }: { app: AppId }) {
  if (app === "monitor") {
    return (
      <section className="appview">
        <div className="monitor">
          <div className="monitor__scene" />
          <span className="monitor__tag">
            <i className="dot dot--green" />
            客廳・即時監控
          </span>
          <span className="monitor__live">
            <i className="dot dot--red" />
            LIVE
          </span>
          <span className="monitor__placeholder">（監視器畫面佔位）</span>
        </div>
      </section>
    );
  }
  const label = APPS.find((a) => a.id === app)?.label;
  return (
    <section className="appview appview--empty">
      <div className="glass appview__todo">
        <TileArt app={app} />
        <strong>{label}</strong>
        <span>功能頁尚未實作</span>
      </div>
    </section>
  );
}
