// 常駐狀態列：品牌、時間、與大腦（core）的連線、電量（僅低電量／未充電時）、設定。
import type { BatteryInfo } from "../hooks";
import { fmtTime } from "../hooks";
import { Icon } from "./Icon";

interface Props {
  now: Date;
  online: boolean;
  battery: BatteryInfo | null;
  /** 在功能頁時顯示返回主畫面 */
  onBack?: () => void;
  onKeyboard?: () => void;
  onSettings: () => void;
}

/** 規格 §3.6：電量只在未充電或低於 20% 時顯示 */
const showBattery = (b: BatteryInfo | null): b is BatteryInfo => !!b && (!b.charging || b.level < 0.2);

export function StatusBar({ now, online, battery, onBack, onKeyboard, onSettings }: Props) {
  return (
    <header className="statusbar">
      <div className="statusbar__left">
        {onBack ? (
          <button className="statusbar__back" onClick={onBack} data-target="back">
            <Icon name="back" />
            主畫面
          </button>
        ) : (
          <span className="statusbar__brand">Ssun</span>
        )}
      </div>
      <div className="statusbar__right">
        <time className="statusbar__time">{fmtTime(now)}</time>
        <span className={`statusbar__conn ${online ? "" : "is-offline"}`} title={online ? "大腦已連線" : "大腦離線"}>
          <Icon name="link" />
          {!online && <span className="statusbar__conn-text">大腦離線・重新連線中</span>}
        </span>
        {showBattery(battery) && (
          <span className={`statusbar__battery ${battery.level < 0.2 ? "is-low" : ""}`}>
            <span className="battery-shape">
              <span style={{ width: `${Math.round(battery.level * 100)}%` }} />
            </span>
            {Math.round(battery.level * 100)}%
          </span>
        )}
        {onKeyboard && (
          <button className="round-btn round-btn--sm" onClick={onKeyboard} aria-label="文字輸入" data-target="keyboard">
            <Icon name="keyboard" />
          </button>
        )}
        <button className="round-btn" onClick={onSettings} aria-label="設定" data-target="settings">
          <Icon name="gear" />
        </button>
      </div>
    </header>
  );
}
