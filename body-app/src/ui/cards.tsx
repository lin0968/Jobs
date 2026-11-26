// 結果卡與共用小元件（spec §3.2、§4）。
import type { ReactNode } from "react";
import type {
  ConfirmCard,
  DeviceCard,
  DoneCard,
  FailureCard,
  IconKey,
  InfoCard,
  Task,
  UiAction,
} from "../view/types";
import { AirConditionerArt, AlarmArt, HomeAppliancesArt, Icon, WeatherArt } from "./Icon";
import { Orb } from "./Orb";

export type OnAction = (action: UiAction) => void;

/** 底部字幕膠囊：可帶小光球或圖示，中間有分隔線 */
export function CaptionPill({
  children,
  lead,
  tone = "final",
  className = "",
}: {
  children: ReactNode;
  lead?: ReactNode;
  tone?: "partial" | "final" | "answer";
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

export function ActionBar({ actions, onAction }: { actions: UiAction[]; onAction: OnAction }) {
  return (
    <div className="actionbar">
      {actions.map((a) => (
        <button
          key={a.id}
          className={`glass pill action action--${a.style} action--${a.id}`}
          onClick={(e) => {
            e.stopPropagation();
            onAction(a);
          }}
          data-target={`action:${a.id}`}
        >
          <ActionIcon id={a.id} />
          {a.label}
        </button>
      ))}
    </div>
  );
}

function ActionIcon({ id }: { id: UiAction["id"] }) {
  switch (id) {
    case "confirm":
      return (
        <span className="badge-icon badge-icon--success">
          <Icon name="check" />
        </span>
      );
    case "cancel":
      return (
        <span className="badge-icon badge-icon--muted">
          <Icon name="x" />
        </span>
      );
    case "retry":
      return <Icon name="refresh" className="action__icon--accent" />;
    case "dismiss":
      return null;
  }
}

/** 成功徽章：綠底白勾 */
export const SuccessBadge = () => (
  <span className="badge-icon badge-icon--success">
    <Icon name="check" />
  </span>
);

// ---------------------------------------------------------------------------

export function InfoCardView({ card }: { card: InfoCard }) {
  return (
    <div className="glass card info">
      <div className="info__main">
        <div className="info__title">
          {card.icon && <Icon name={card.icon} className="icon--accent" />}
          {card.title}
        </div>
        <div className="info__primary">{card.primary}</div>
      </div>
      <span className="divider divider--v info__divider" />
      <div className="info__side">
        {card.visual && <WeatherArt visual={card.visual} />}
        {card.secondary && <div className="info__secondary">{card.secondary}</div>}
      </div>
      {card.stats && (
        <div className="info__stats">
          {card.stats.map((s, i) => (
            <span key={s.label} className="info__stat">
              {i > 0 && <span className="divider" />}
              <Icon name={s.icon} className={`icon--stat icon--${s.icon}`} />
              {s.label}
              <strong>{s.value}</strong>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

const ART: Partial<Record<IconKey, () => ReactNode>> = {
  alarm: () => <AlarmArt />,
};

export function DoneCardView({ card }: { card: DoneCard }) {
  const art = ART[card.icon];
  return (
    <div className="glass card done">
      <span className="done__art">{art ? art() : <Icon name={card.icon} />}</span>
      <span className="divider divider--v" />
      <div className="done__values">
        <div className="done__primary">{card.primary}</div>
        {card.secondary && (
          <div className="done__secondary">
            <Icon name="calendar" />
            {card.secondary}
          </div>
        )}
      </div>
    </div>
  );
}

export function DeviceCardView({ card }: { card: DeviceCard }) {
  return (
    <div className="glass card device">
      <span className="device__art">
        {card.device.type === "air_conditioner" ? <AirConditionerArt /> : <Icon name="home" />}
      </span>
      <span className="divider divider--v" />
      <div className="device__values">
        <div className="device__name">
          <Icon name="home" className="icon--muted" />
          {card.device.name}
        </div>
        <div className="device__primary">{card.primary}</div>
        {card.attributes && (
          <div className="device__attrs">
            {card.attributes.map((a, i) => (
              <span key={a.label}>
                {i > 0 && <span className="divider" />}
                <Icon name={a.icon} className={`icon--${a.icon}`} />
                {a.label}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** R1：只有 confirmed 才出現綠勾「設定完成」 */
export function DeviceResultPill({ card }: { card: DeviceCard }) {
  return (
    <CaptionPill
      lead={<Orb variant="speaking" size="xs" rings={false} />}
      className={card.confirmed ? "caption--success" : ""}
    >
      {card.confirmed ? (
        <>
          <SuccessBadge />
          設定完成
        </>
      ) : (
        <>
          <Icon name="send" className="icon--accent" />
          指令已送出
        </>
      )}
    </CaptionPill>
  );
}

export function FailureCardView({ card }: { card: FailureCard }) {
  return (
    <div className="glass card failure">
      {card.icon && (
        <>
          <span className="failure__art">
            {card.icon === "air_conditioner" ? <AirConditionerArt offline /> : <Icon name={card.icon} />}
          </span>
          <span className="divider divider--v" />
        </>
      )}
      <div className="failure__text">
        <div className="failure__title">{card.title}</div>
        {card.question && <div className="failure__question">{card.question}</div>}
      </div>
    </div>
  );
}

export function ConfirmCardView({ card }: { card: ConfirmCard }) {
  return (
    <div className="glass card confirm">
      {card.icon && (
        <>
          <span className="confirm__art">
            {card.icon === "home_power" ? <HomeAppliancesArt /> : <Icon name={card.icon} />}
          </span>
          <span className="divider divider--v" />
        </>
      )}
      <div className="confirm__question">{card.question}</div>
    </div>
  );
}

/** UI-12B：只有 progress 為數字時才使用（R2） */
export function ProgressCardView({ task, progress }: { task: Task; progress: number }) {
  const pct = Math.round(Math.min(1, Math.max(0, progress)) * 100);
  return (
    <div className="glass card progress">
      <div className="progress__title">
        {task.icon && <Icon name={task.icon} className="icon--accent" />}
        <span className="divider" />
        {task.title}
      </div>
      <div className="progress__body">
        <Orb variant="thinking" size="sm" rings={false} />
        <div className="progress__pct">{pct}%</div>
      </div>
      <div className="progress__bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <span style={{ width: `${pct}%` }} />
      </div>
      {task.step && (
        <CaptionPill lead={<Icon name="pencil" className="icon--accent" />} className="progress__step">
          {task.step}
        </CaptionPill>
      )}
    </div>
  );
}
