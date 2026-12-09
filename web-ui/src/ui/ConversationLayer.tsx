// 對話層：依 Screen（由快照推得）組裝畫面。
// presentation = expanded → 全螢幕蓋住底層（UI-03～UI-12）；compact → 底部浮動條（UI-13）。
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { LayerView, Screen } from "../view/model";
import { deviceStatusText, deviceValueText, percentText } from "../view/model";
import {
  type Act,
  CancelLink,
  CaptionPill,
  ConfirmActions,
  ConfirmCardView,
  DeviceCardView,
  DeviceResultPill,
  ErrorActions,
  ErrorCardView,
  InfoCardView,
  ProgressCardView,
  QuickDoneCardView,
  SuccessBadge,
  Wave,
  WeatherCardView,
} from "./cards";
import { DeviceArt, Icon, WeatherArt } from "./icons";
import { Orb, type OrbVariant } from "./Orb";

interface Props {
  layer: LayerView;
  act: Act;
  /** TTS 正在播放（光球律動） */
  speaking: boolean;
}

export function ConversationLayer({ layer, act, speaking }: Props) {
  const wake = () => act("wake");
  return layer.presentation === "expanded" ? (
    <section className={`convo convo--expanded screen--${layer.screen.id}`} key={layer.key} aria-live="polite">
      <Expanded screen={layer.screen} act={act} wake={wake} speaking={speaking} />
      {layer.awaitingFollowUp && (
        <div className="followup-chip" role="status">
          <Wave />
          麥克風在聽・可以繼續說
        </div>
      )}
    </section>
  ) : (
    <section className={`convo convo--compact screen--${layer.screen.id}`} key={layer.key} aria-live="polite">
      <Compact screen={layer.screen} act={act} wake={wake} />
    </section>
  );
}

/** 文字回答：太長被截斷時，點一下展開全文（可捲動），再點收合 */
function AnswerCaption({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  // 只有真的被截斷時才顯示「點一下看全文」（短回答已完整顯示，提示是多餘的）
  const [clamped, setClamped] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (open) return;
    const el = ref.current?.querySelector<HTMLElement>(".caption__text");
    // 容許行高的捨入誤差（兩行的短句曾被誤判成截斷）
    setClamped(!!el && el.scrollHeight > el.clientHeight + 8);
  }, [text, open]);
  const cls = `${text.length > 30 ? "caption--long" : ""}${open ? " caption--open" : ""}`;
  return (
    <div
      ref={ref}
      className="caption-toggle"
      role="button"
      tabIndex={0}
      aria-expanded={open}
      aria-label={open ? "收合回答" : "展開完整回答"}
      onClick={(e) => {
        e.stopPropagation();
        setOpen((o) => !o);
      }}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setOpen((o) => !o)}
    >
      <CaptionPill tone="answer" className={cls}>
        {open ? text.replace(/；(?=\d+[.、])/g, "\n") : text}
      </CaptionPill>
      {(clamped || open) && <div className="caption-toggle__hint">{open ? "點一下收合" : "點一下看全文"}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 全螢幕
// ---------------------------------------------------------------------------

function Expanded({ screen, act, wake, speaking }: { screen: Screen; act: Act; wake: () => void; speaking: boolean }) {
  switch (screen.id) {
    case "listening":
      return (
        <Layout
          variant="orb"
          headline="我在聽…"
          hero={<Orb variant="listening" size="lg" />}
          footer={
            <>
              {screen.transcript ? <CaptionPill>{screen.transcript}</CaptionPill> : null}
              <CancelLink onClick={() => act("cancel")} label="停止" />
            </>
          }
        />
      );
    case "thinking":
      return (
        <Layout
          variant="orb"
          headline="思考中…"
          hero={<Orb variant="thinking" size="lg" onTap={wake} label="打斷並重新說話" />}
          footer={
            <>
              {screen.transcript ? <CaptionPill>{screen.transcript}</CaptionPill> : null}
              <CancelLink onClick={() => act("cancel")} label="停止" />
            </>
          }
        />
      );
    case "speech":
      return (
        <Layout
          variant="orb"
          hero={<Orb variant="speaking" size="xl" onTap={wake} label="打斷並重新說話" />}
          footer={<AnswerCaption text={screen.card.text} />}
        />
      );
    case "weather":
      return (
        <Layout
          variant="card"
          hero={<WeatherCardView card={screen.card} />}
          footer={
            screen.card.summary ? (
              <CaptionPill lead={<Orb variant={speaking ? "speaking" : "idle"} size="xs" rings={false} />}>
                {screen.card.summary}
              </CaptionPill>
            ) : null
          }
        />
      );
    case "info":
      return (
        <Layout
          variant="card"
          hero={<InfoCardView card={screen.card} />}
          footer={
            screen.card.summary ? (
              <CaptionPill lead={<Orb variant={speaking ? "speaking" : "idle"} size="xs" rings={false} />}>
                {screen.card.summary}
              </CaptionPill>
            ) : null
          }
        />
      );
    case "quick_done":
      return (
        <Layout
          variant="done"
          hero={
            <>
              <Orb variant="success" size="md" />
              <div className="headline done__title">{screen.card.title}</div>
            </>
          }
          footer={<QuickDoneCardView card={screen.card} />}
        />
      );
    case "device":
      return <Layout variant="card" hero={<DeviceCardView card={screen.card} />} footer={<DeviceResultPill card={screen.card} />} />;
    case "confirm":
      return (
        <Layout
          variant="decision"
          hero={
            <>
              <Orb variant="question" size="md" />
              <ConfirmCardView card={screen.card} />
            </>
          }
          footer={<ConfirmActions card={screen.card} act={act} />}
        />
      );
    case "error":
      return (
        <Layout
          variant="decision"
          hero={
            <>
              <Orb variant="warning" size="md" />
              <ErrorCardView card={screen.card} />
            </>
          }
          footer={<ErrorActions card={screen.card} actions={screen.actions} act={act} />}
        />
      );
    case "follow_up":
      return (
        <Layout
          variant="orb"
          hero={<Orb variant="follow_up" size="lg" onTap={wake} label="繼續說話" />}
          footer={
            <div className="followup">
              <div className="headline followup__title">我在這裡</div>
              <div className="followup__sub">
                <Wave />
                可以繼續說
                <Wave />
              </div>
            </div>
          }
        />
      );
    case "working": {
      const { card, progress } = screen;
      if (progress !== null) {
        return <Layout variant="card" hero={<ProgressCardView card={card} progress={progress} act={act} />} />;
      }
      // UI-12A：不確定進度，只有轉圈，不顯示任何百分比（R2）
      return (
        <Layout
          variant="orb"
          headline="正在處理…"
          hero={<Orb variant="working" size="lg" />}
          footer={
            <div className="working-footer">
              <CaptionPill lead={<Icon name="document" className="icon--accent" />}>{card.title}</CaptionPill>
              {(card.step && card.step !== card.title) || card.cancellable ? (
                <div className="working-footer__sub">
                  {card.step && card.step !== card.title && <span>{card.step}</span>}
                  {card.cancellable && <CancelLink onClick={() => act("cancel", card.request_id)} />}
                </div>
              ) : null}
            </div>
          }
        />
      );
    }
    case "pending":
      return <Layout variant="orb" hero={<Orb variant={pendingOrb(screen.phase)} size="lg" />} />;
  }
}

function pendingOrb(phase: "responding" | "confirming" | "working" | "error"): OrbVariant {
  switch (phase) {
    case "responding":
      return "speaking";
    case "confirming":
      return "question";
    case "working":
      return "working";
    case "error":
      return "warning";
  }
}

function Layout({
  variant,
  headline,
  hero,
  footer,
}: {
  variant: "orb" | "card" | "done" | "decision";
  headline?: string;
  hero: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div className={`layout layout--${variant}${headline ? " layout--headline" : ""}`}>
      {headline && <div className="layout__headline headline">{headline}</div>}
      <div className="layout__hero">{hero}</div>
      {footer && <div className="layout__footer">{footer}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 浮動（UI-13）：左光球｜中主訊息＋次訊息｜右主數值或動作
// ---------------------------------------------------------------------------

function Compact({ screen, act, wake }: { screen: Screen; act: Act; wake: () => void }) {
  const [open, setOpen] = useState(false);
  let expandable = false;
  let orb: OrbVariant = "speaking";
  let main: ReactNode = null;
  let sub: ReactNode = null;
  let right: ReactNode = null;
  let dismissable = true;

  switch (screen.id) {
    case "listening":
      orb = "listening";
      main = screen.transcript ?? "我在聽…";
      sub = (
        <>
          <Icon name="mic" className="icon--accent" />
          聆聽中
        </>
      );
      dismissable = false;
      break;
    case "thinking":
      orb = "thinking";
      main = screen.transcript ?? "思考中…";
      sub = "思考中…";
      dismissable = false;
      break;
    case "speech":
      main = screen.card.text;
      // 長回答：點一下看全文（小卡片只放得下兩行）
      expandable = screen.card.text.length > 40;
      if (expandable) sub = open ? "點一下收合" : "點一下看全文";
      break;
    case "weather":
      main = `${screen.card.location}・${screen.card.day_label}`;
      sub = screen.card.summary || screen.card.condition;
      right = (
        <span className="compact__value-group">
          <WeatherArt icon={screen.card.icon} />
          <span className="compact__value">{Math.round(screen.card.temp_c)}°C</span>
        </span>
      );
      break;
    case "info":
      main = screen.card.title;
      sub = screen.card.summary || screen.card.body;
      break;
    case "quick_done":
      orb = "success";
      main = screen.card.title;
      sub = (
        <>
          <SuccessBadge />
          {screen.card.caption ?? "完成"}
        </>
      );
      right = <span className="compact__value">{screen.card.value}</span>;
      break;
    case "device":
      main = screen.card.summary;
      sub = (
        <>
          {screen.card.confirmed ? <SuccessBadge /> : <Icon name="send" className="icon--accent" />}
          {deviceStatusText(screen.card)}
        </>
      );
      right = (
        <span className="compact__device">
          <DeviceArt icon={screen.card.device_icon} />
          <span className="compact__value">{deviceValueText(screen.card)}</span>
        </span>
      );
      break;
    case "confirm":
      orb = "question";
      main = screen.card.question;
      sub = screen.card.detail ?? null;
      right = <ConfirmActions card={screen.card} act={act} compact />;
      dismissable = false;
      break;
    case "error":
      orb = "warning";
      main = screen.card.title;
      sub = screen.card.reason;
      right = <ErrorActions card={screen.card} actions={screen.actions} act={act} compact />;
      dismissable = false;
      break;
    case "working": {
      const { card, progress } = screen;
      orb = "working";
      main = card.title;
      if (progress === null) {
        sub = card.step && card.step !== card.title ? card.step : "處理中…";
      } else {
        const pct = percentText(progress)!;
        sub = (
          <>
            <span className="compact__bar">
              <span style={{ width: pct }} />
            </span>
            {card.step}
          </>
        );
        right = <span className="compact__value">{pct}</span>;
      }
      if (card.cancellable) {
        right = (
          <>
            {right}
            <CancelLink onClick={() => act("cancel", card.request_id)} />
          </>
        );
      }
      break;
    }
    case "follow_up":
      orb = "follow_up";
      main = "我在這裡";
      sub = "可以繼續說";
      break;
    case "pending":
      orb = pendingOrb(screen.phase);
      main = "…";
      break;
  }

  return (
    <div className="glass compact">
      <Orb variant={orb} size="sm" rings={false} onTap={wake} label="喚醒" />
      <span className="divider divider--v" />
      <div className="compact__text">
        <div
          className={`compact__main${open ? " compact__main--open" : ""}`}
          {...(expandable
            ? {
                role: "button",
                tabIndex: 0,
                "aria-expanded": open,
                onClick: (e: React.MouseEvent) => {
                  e.stopPropagation();
                  setOpen((o) => !o);
                },
              }
            : {})}
        >
          {main}
        </div>
        {sub && <div className="compact__sub">{sub}</div>}
      </div>
      {right && (
        <>
          <span className="divider divider--v" />
          <div className="compact__right">{right}</div>
        </>
      )}
      {dismissable && (
        <button
          type="button"
          className="compact__close"
          aria-label="收起"
          onClick={(e) => {
            e.stopPropagation();
            act("dismiss");
          }}
        >
          <Icon name="x" />
        </button>
      )}
    </div>
  );
}
