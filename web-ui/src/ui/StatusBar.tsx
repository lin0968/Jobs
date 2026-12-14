// 常駐狀態列（選稿每張都有）：品牌 Ssun｜時間、連線、電量、設定齒輪。
// 連線圖示代表「與 agent（大腦）的連線」，不是 Wi-Fi 訊號強度。
import { AccountContext } from "../auth/AuthGate";
import { logout } from "../auth/session";
import { useContext, useEffect, useState } from "react";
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
  /** 返回鍵的說明（主畫面＝回到時鐘、應用程式頁＝返回主畫面） */
  backLabel?: string;
  onKeyboard: () => void;
  onGoHome: () => void;
  onGoStandby: () => void;
  /** debug 模式直接顯示鍵盤按鈕 */
  showKeyboard: boolean;
}

export function StatusBar(p: Props) {
  const username = useContext(AccountContext);
  const [menu, setMenu] = useState(false);
  // 點選單外面、按 Esc 都要能關掉選單（不要一直蓋在確認卡上）
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    const t = window.setTimeout(() => document.addEventListener("pointerdown", close), 0);
    document.addEventListener("keydown", onKey);
    return () => {
      window.clearTimeout(t);
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", onKey);
    };
  }, [menu]);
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
          <button type="button" className="statusbar__back" onClick={p.onBack} aria-label={p.backLabel ?? "返回主畫面"}>
            <Icon name="back" />
          </button>
        )}
        <span className="statusbar__brand">Ssun</span>
      </div>
      <div className="statusbar__right">
        <time className="statusbar__time">{fmtTime(p.now)}</time>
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
        {p.showKeyboard && (
          <button type="button" className="round-btn round-btn--sm" onClick={p.onKeyboard} aria-label="文字輸入">
            <Icon name="keyboard" />
          </button>
        )}
        <button
          type="button"
          className="round-btn"
          aria-label="選單"
          aria-expanded={menu}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => {
            e.stopPropagation();
            setMenu((m) => !m);
          }}
        >
          <Icon name="gear" />
        </button>
      </div>
      {menu && (
        <div
          className="glass quickmenu"
          role="menu"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => e.stopPropagation()}
        >
          <button type="button" role="menuitem" onClick={() => (setMenu(false), p.onKeyboard())}>
            <Icon name="keyboard" /> 文字輸入
          </button>
          <button type="button" role="menuitem" onClick={() => (setMenu(false), p.onGoHome())}>
            <Icon name="apps" /> 應用程式
          </button>
          <button type="button" role="menuitem" onClick={() => (setMenu(false), p.onGoStandby())}>
            <Icon name="alarm" /> 回到時鐘
          </button>
          {username && (
            <button type="button" role="menuitem" onClick={logout}>
              <Icon name="logout" /> 登出 <span className="account-name">{username}</span>
            </button>
          )}
        </div>
      )}
    </header>
  );
}
