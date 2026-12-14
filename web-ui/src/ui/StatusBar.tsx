// 常駐狀態列（選稿每張都有）：品牌 Ssun｜時間、連線、電量、設定齒輪。
// 連線圖示代表「與 agent（大腦）的連線」，不是 Wi-Fi 訊號強度。
import { useContext } from "react";
import { WakeContext } from "../wake/useWake";
import type { BatteryInfo } from "../hooks/useBattery";
import { fmtTime } from "../hooks/useClock";
import type { LinkState } from "../view/model";
import { Icon } from "./icons";

interface Props {
  now: Date;
  link: LinkState;
  modelOnline: boolean;
  battery: BatteryInfo | null;
  /** 麥克風／鏡頭問題（HTTPS、權限）；顯示在狀態列 */
  mediaProblem: string | null;
  micOn: boolean;
  /** 在功能頁時顯示返回 */
  onBack?: () => void;
  onBrand: () => void;
  brandLabel: string;
  onSettings?: () => void;
}

export function StatusBar(p: Props) {
  const wake = useContext(WakeContext);
  const linkLabel =
    p.link === "online"
      ? p.modelOnline
        ? "已連線"
        : "模型離線"
      : p.link === "connecting"
        ? "連線中…"
        : "離線・重新連線中";
  const linkClass = p.link === "online" ? (p.modelOnline ? "" : " is-warn") : p.link === "offline" ? " is-offline" : " is-connecting";

  return (
    <header className="statusbar">
      <div className="statusbar__left">
        {p.onBack && (
          <button type="button" className="statusbar__back" onClick={p.onBack} aria-label="返回應用程式">
            <Icon name="back" />
          </button>
        )}
        <button type="button" className="statusbar__brand" onClick={p.onBrand} aria-label={p.brandLabel}>Ssun</button>
      </div>
      <div className="statusbar__right">
        <time className="statusbar__time">{fmtTime(p.now)}</time>
        {!p.micOn && wake && (wake.stage === "listening" || wake.stage === "checking" || wake.stage === "recording") && (
          <span className="wake-light" role="status"
            aria-label={wake.stage === "recording" ? "聲紋錄製中" : "語音喚醒已啟用"}
            title={wake.stage === "recording" ? "聲紋錄製中" : "請說「" + wake.prefs?.keyword + "」"}>
            <Icon name="mic" />
          </span>
        )}
        {p.micOn && <Icon name="mic" className="statusbar__mic" />}
        {p.mediaProblem && (
          <span className="statusbar__problem" title={p.mediaProblem}>
            <Icon name="mic_off" />
          </span>
        )}
        <span className={`statusbar__link${linkClass}`} title={linkLabel} aria-label={linkLabel}>
          <Icon name={p.link === "offline" ? "wifi_off" : "wifi"} />
          {(p.link !== "online" || !p.modelOnline) && <span className="statusbar__link-text">{linkLabel}</span>}
        </span>
        {p.battery && (
          <span className={`statusbar__battery${p.battery.level < 0.2 && !p.battery.charging ? " is-low" : ""}`}>
            <span className="battery-shape">
              <span style={{ width: `${Math.round(p.battery.level * 100)}%` }} />
            </span>
            {Math.round(p.battery.level * 100)}%
          </span>
        )}
        {p.onSettings && (
          <button type="button" className="round-btn" aria-label="設定" onClick={p.onSettings}>
            <Icon name="gear" />
          </button>
        )}
      </div>
    </header>
  );
}
