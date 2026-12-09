// 結果卡與共用小元件（UI-05～UI-12）。全部是快照資料的純呈現。
import { useEffect, useState, type ReactNode } from "react";
import type {
  ConfirmCard,
  DeviceCard,
  ErrorAction,
  ErrorCard,
  InfoCard,
  QuickDoneCard,
  UiAction,
  WeatherCard,
  WorkingCard,
} from "../protocol";
import { deviceStatusText, deviceValueText, percentText } from "../view/model";
import { DeviceArt, ErrorArt, HomeAppliancesArt, Icon, QuickDoneArt, WeatherArt } from "./icons";
import { Orb } from "./Orb";

/** 送出語意動作（ui_action） */
export type Act = (action: UiAction, requestId?: string | null) => void;

/** 字幕膠囊：可帶前導圖示（小光球或線條圖示），中間有分隔線 */
export function CaptionPill({
  children,
  lead,
  tone = "final",
  className = "",
}: {
  children: ReactNode;
  lead?: ReactNode;
  tone?: "final" | "answer" | "muted";
  className?: string;
}) {
  return (
    <div className={`glass pill caption caption--${tone} ${className}`}>
      {lead && (
        <>
          <span className="caption__lead">{lead}</span>
          <span className="divider" />
        </>
      )}
      <span className="caption__text">{children}</span>
    </div>
  );
}

export const SuccessBadge = () => (
  <span className="badge badge--success">
    <Icon name="check" />
  </span>
);

const MutedXBadge = () => (
  <span className="badge badge--muted">
    <Icon name="x" />
  </span>
);

/** 大按鈕（確認／取消／重試）；不送座標，只送語意動作 */
export function ActionButton({
  kind,
  label,
  onClick,
  disabled,
  compact,
}: {
  kind: "confirm" | "reject" | "retry" | "cancel";
  label: string;
  onClick: () => void;
  disabled?: boolean;
  compact?: boolean;
}) {
  const icon =
    kind === "confirm" ? (
      <SuccessBadge />
    ) : kind === "reject" ? (
      <MutedXBadge />
    ) : kind === "retry" ? (
      <Icon name="refresh" className="action__icon action__icon--accent" />
    ) : (
      <Icon name="x" className="action__icon action__icon--muted" />
    );
  return (
    <button
      type="button"
      className={`glass pill action action--${kind}${compact ? " action--compact" : ""}`}
      disabled={disabled}
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}

const ERROR_LABEL: Record<ErrorAction, string> = { retry: "重新嘗試", cancel: "取消" };

export function ErrorActions({
  card,
  actions,
  act,
  compact,
}: {
  card: ErrorCard;
  actions: ErrorAction[];
  act: Act;
  compact?: boolean;
}) {
  return (
    <div className={`actionbar${compact ? " actionbar--compact" : ""}`}>
      {actions.map((a) => (
        <ActionButton key={a} kind={a} label={ERROR_LABEL[a]} compact={compact} onClick={() => act(a, card.request_id)} />
      ))}
    </div>
  );
}

/** 確認卡倒數：從畫面出現時開始，到 0 時停用「確認」（R3：逾時＝取消，實際取消由 agent 執行） */
export function useCountdown(seconds: number, key: string): number {
  const [left, setLeft] = useState(seconds);
  useEffect(() => {
    const start = Date.now();
    setLeft(seconds);
    if (!(seconds > 0)) return;
    const t = setInterval(() => {
      const l = Math.max(0, Math.ceil(seconds - (Date.now() - start) / 1000));
      setLeft(l);
      if (l <= 0) clearInterval(t);
    }, 250);
    return () => clearInterval(t);
  }, [seconds, key]);
  return left;
}

export function ConfirmActions({ card, act, compact }: { card: ConfirmCard; act: Act; compact?: boolean }) {
  const left = useCountdown(card.timeout_s, card.request_id);
  const expired = card.timeout_s > 0 && left <= 0;
  return (
    <div className="confirm-actions">
      <div className={`actionbar${compact ? " actionbar--compact" : ""}`}>
        <ActionButton
          kind="confirm"
          label={card.confirm_label || "確認"}
          compact={compact}
          disabled={expired}
          onClick={() => act("confirm", card.request_id)}
        />
        <ActionButton kind="reject" label={card.cancel_label || "取消"} compact={compact} onClick={() => act("reject", card.request_id)} />
      </div>
      {card.timeout_s > 0 && (
        <div className="countdown" aria-live="polite">
          {expired ? "已逾時，不會執行" : `${left} 秒後未回應將自動取消`}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 卡片本體
// ---------------------------------------------------------------------------

/** UI-06 天氣 */
export function WeatherCardView({ card }: { card: WeatherCard }) {
  const stats: { icon: string; label: string; value: string }[] = [];
  if (card.rain_pct != null) stats.push({ icon: "umbrella", label: "降雨機率", value: `${card.rain_pct}%` });
  if (card.wind_kmh != null) stats.push({ icon: "wind", label: "風速", value: `${card.wind_kmh} km/h` });
  if (card.humidity_pct != null) stats.push({ icon: "humidity", label: "濕度", value: `${card.humidity_pct}%` });
  return (
    <div className="glass card weather">
      <div className="weather__main">
        <div className="card-title">
          <Icon name="location" className="icon--accent" />
          <span>
            {card.location}・{card.day_label}
          </span>
        </div>
        <div className="hero-number">{Math.round(card.temp_c)}°C</div>
      </div>
      <span className="divider divider--v weather__divider" />
      <div className="weather__side">
        <WeatherArt icon={card.icon} />
        <div className="weather__condition">{card.condition}</div>
      </div>
      {stats.length > 0 && (
        <div className="stats">
          {stats.map((s, i) => (
            <span key={s.label} className="stat">
              {i > 0 && <span className="divider" />}
              <Icon name={s.icon} className={`stat__icon stat__icon--${s.icon}`} />
              <span className="stat__label">{s.label}</span>
              <strong>{s.value}</strong>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

/** UI-06 泛用資訊卡 */
export function InfoCardView({ card }: { card: InfoCard }) {
  const items = card.items ?? [];
  return (
    <div className="glass card info">
      <div className="card-title">{card.title}</div>
      <div className="info__body">{card.body}</div>
      {items.length > 0 && (
        <dl className="info__items">
          {items.map((it, i) => (
            <div key={`${it.label}-${i}`} className="info__item">
              <dt>{it.label}</dt>
              <dd>{it.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

/** UI-07 簡短任務完成：值卡（標題與勾勾光球在外層） */
export function QuickDoneCardView({ card }: { card: QuickDoneCard }) {
  return (
    <div className="glass card quick">
      <span className="quick__art">
        <QuickDoneArt icon={card.icon} />
      </span>
      <span className="divider divider--v" />
      <div className="quick__values">
        <div className="hero-number quick__value">{card.value}</div>
        {card.caption && (
          <div className="quick__caption">
            <Icon name="calendar" />
            {card.caption}
          </div>
        )}
      </div>
    </div>
  );
}

/** UI-08 設備卡 */
export function DeviceCardView({ card }: { card: DeviceCard }) {
  const attrs = card.attrs ?? [];
  return (
    <div className="glass card device">
      <span className="device__art">
        <DeviceArt icon={card.device_icon} />
      </span>
      <span className="divider divider--v" />
      <div className="device__values">
        <div className="card-title">
          <Icon name="home" className="icon--brand" />
          <span>
            {card.room}
            {card.device}
          </span>
        </div>
        <div className="hero-number">{deviceValueText(card)}</div>
        {attrs.length > 0 && (
          <div className="device__attrs">
            {attrs.map((a, i) => (
              <span key={`${a.label}-${i}`}>
                {i > 0 && <span className="divider" />}
                <Icon name={a.icon} className="icon--accent" />
                {a.label}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** UI-08 底部結果膠囊。R1：只有 confirmed 才出現綠勾與「設定完成」 */
export function DeviceResultPill({ card }: { card: DeviceCard }) {
  return (
    <CaptionPill
      lead={<Orb variant="speaking" size="xs" rings={false} />}
      className={card.confirmed ? "caption--success" : "caption--pending"}
    >
      {card.confirmed ? <SuccessBadge /> : <Icon name="send" className="icon--accent" />}
      {deviceStatusText(card)}
    </CaptionPill>
  );
}

/** UI-09 確認卡 */
export function ConfirmCardView({ card }: { card: ConfirmCard }) {
  const icon = card.icon ?? null;
  return (
    <div className="glass card confirm">
      {icon && (
        <>
          <span className="confirm__art">
            {icon === "home_power" ? <HomeAppliancesArt /> : <Icon name={icon} className="confirm__icon" />}
          </span>
          <span className="divider divider--v" />
        </>
      )}
      <div className="confirm__text">
        <div className="confirm__question">{card.question}</div>
        {card.detail && <div className="confirm__detail">{card.detail}</div>}
      </div>
    </div>
  );
}

/** UI-10 失敗卡 */
export function ErrorCardView({ card }: { card: ErrorCard }) {
  return (
    <div className="glass card failure">
      <span className="failure__art">
        <ErrorArt />
      </span>
      <span className="divider divider--v" />
      <div className="failure__text">
        <div className="failure__title">{card.title}</div>
        {card.reason && <div className="failure__reason">{card.reason}</div>}
      </div>
    </div>
  );
}

/** UI-12B 長時間任務：只有 progress 為數字時使用（R2） */
export function ProgressCardView({
  card,
  progress,
  act,
}: {
  card: WorkingCard;
  progress: number;
  act: Act;
}) {
  const pct = percentText(progress)!;
  return (
    <div className="glass card progress">
      <div className="progress__head">
        <div className="card-title progress__title">
          <Icon name="report" className="icon--accent" />
          <span className="divider" />
          <span>{card.title}</span>
        </div>
        {card.cancellable && <CancelLink onClick={() => act("cancel", card.request_id)} />}
      </div>
      <div className="progress__body">
        <Orb variant="thinking" size="sm" rings={false} />
        <div className="hero-number progress__pct">{pct}</div>
      </div>
      <div
        className="progress__bar"
        role="progressbar"
        aria-valuenow={Math.round(progress * 100)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <span style={{ width: pct }} />
      </div>
      {card.step && (
        <CaptionPill lead={<Icon name="pencil" className="icon--accent" />} className="progress__step">
          {card.step}
        </CaptionPill>
      )}
    </div>
  );
}

export function CancelLink({ onClick, label = "取消" }: { onClick: () => void; label?: string }) {
  return (
    <button
      type="button"
      className="cancel-link"
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
    >
      <Icon name="x" />
      {label}
    </button>
  );
}

/** UI-11 下方的聲波裝飾 */
export const Wave = () => (
  <span className="wave" aria-hidden="true">
    <i />
    <i />
    <i />
    <i />
    <i />
  </span>
);
