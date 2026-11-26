// 對話層：依 phase + card/task 組裝畫面；presentation 決定全螢幕（expanded）或底部浮動（compact）。
import type { ReactNode } from "react";
import type { BaseView, ConversationView } from "../view/types";
import { Icon } from "./Icon";
import { Orb } from "./Orb";
import {
  ActionBar,
  CaptionPill,
  ConfirmCardView,
  DeviceCardView,
  DeviceResultPill,
  DoneCardView,
  FailureCardView,
  InfoCardView,
  ProgressCardView,
  SuccessBadge,
  type OnAction,
} from "./cards";

export type Presentation = "expanded" | "compact" | "hidden";

/** spec §1 呈現模式規則 */
export function presentationFor(base: BaseView, view: ConversationView): Presentation {
  if (view.phase === "idle" || view.phase === "sleeping") return "hidden";
  if (base.kind !== "app") return "expanded";
  // 功能頁上：決策與需要閱讀的資訊改用全螢幕，其餘浮動
  if (view.phase === "confirming") return "expanded";
  if (view.phase === "responding" && view.card?.kind === "info") return "expanded";
  return "compact";
}

/** compact 模式下會自動收起的結果（成功／資訊類；失敗不自動收起） */
export function autoCollapses(view: ConversationView): boolean {
  if (view.phase === "follow_up") return true;
  if (view.phase !== "responding") return false;
  return view.card?.kind !== "failure";
}

interface Props {
  view: ConversationView;
  presentation: Exclude<Presentation, "hidden">;
  onAction: OnAction;
}

export function ConversationLayer({ view, presentation, onAction }: Props) {
  return presentation === "expanded" ? (
    <section className={`convo convo--expanded phase--${view.phase}`} key={stageKey(view)}>
      <Expanded view={view} onAction={onAction} />
    </section>
  ) : (
    <section className={`convo convo--compact phase--${view.phase}`} key={stageKey(view)}>
      <Compact view={view} onAction={onAction} />
    </section>
  );
}

/** 只有「畫面種類」改變時才重新播放進場動畫（字幕更新不重播） */
const stageKey = (v: ConversationView) => `${v.phase}:${v.card?.kind ?? ""}:${v.task?.progress == null ? "i" : "d"}`;

// ---------------------------------------------------------------------------
// 全螢幕
// ---------------------------------------------------------------------------

function Expanded({ view, onAction }: { view: ConversationView; onAction: OnAction }) {
  const { phase, transcript, card, task } = view;

  switch (phase) {
    case "listening":
      return (
        <Layout
          headline="我在聽…"
          hero={<Orb variant="listening" size="lg" />}
          footer={
            transcript?.text ? (
              <CaptionPill tone={transcript.final ? "final" : "partial"}>{transcript.text}</CaptionPill>
            ) : null
          }
        />
      );
    case "thinking":
      return (
        <Layout
          headline="思考中…"
          hero={<Orb variant="thinking" size="lg" />}
          footer={transcript?.text ? <CaptionPill>{transcript.text}</CaptionPill> : null}
        />
      );
    case "working":
      if (!task) return <Layout headline="正在處理…" hero={<Orb variant="working" size="lg" />} />;
      if (task.progress == null) {
        return (
          <Layout
            headline="正在處理…"
            hero={<Orb variant="working" size="lg" />}
            footer={
              <CaptionPill lead={task.icon && <Icon name={task.icon} className="icon--accent" />}>
                {task.step ?? task.title}
              </CaptionPill>
            }
          />
        );
      }
      return <Layout hero={<ProgressCardView task={task} progress={task.progress} />} className="layout--card" />;
    case "follow_up":
      return (
        <Layout
          hero={<Orb variant="follow_up" size="lg" />}
          footer={
            <div className="followup">
              <div className="followup__title">我在這裡</div>
              <div className="followup__sub">
                <Wave />
                可以繼續說
                <Wave />
              </div>
            </div>
          }
          className="layout--followup"
        />
      );
    case "confirming":
      if (card?.kind !== "confirm") return null;
      return (
        <Layout
          hero={
            <div className="stack-orb-card">
              <Orb variant="question" size="md" />
              <ConfirmCardView card={card} />
            </div>
          }
          footer={<ActionBar actions={card.actions} onAction={onAction} />}
          className="layout--card"
        />
      );
    case "responding":
      switch (card?.kind) {
        case undefined:
        case "message":
          return (
            <Layout
              hero={<Orb variant="speaking" size="xl" />}
              footer={<CaptionPill tone="answer">{card?.text ?? ""}</CaptionPill>}
              className="layout--message"
            />
          );
        case "info":
          return (
            <Layout
              hero={<InfoCardView card={card} />}
              footer={
                card.summary ? (
                  <CaptionPill lead={<Orb variant="speaking" size="xs" rings={false} />}>{card.summary}</CaptionPill>
                ) : null
              }
              className="layout--card"
            />
          );
        case "done":
          return (
            <Layout
              hero={
                <div className="done-stack">
                  <Orb variant="success" size="md" />
                  <div className="headline">{card.title}</div>
                  <DoneCardView card={card} />
                </div>
              }
              className="layout--card"
            />
          );
        case "device":
          return (
            <Layout hero={<DeviceCardView card={card} />} footer={<DeviceResultPill card={card} />} className="layout--card" />
          );
        case "failure":
          return (
            <Layout
              hero={
                <div className="stack-orb-card">
                  <Orb variant="warning" size="md" />
                  <FailureCardView card={card} />
                </div>
              }
              footer={<ActionBar actions={card.actions} onAction={onAction} />}
              className="layout--card"
            />
          );
        case "confirm":
          return null;
      }
      return null;
    case "idle":
    case "sleeping":
      return null;
  }
}

function Layout({
  headline,
  hero,
  footer,
  className = "",
}: {
  headline?: string;
  hero: ReactNode;
  footer?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`layout ${className}`}>
      {headline && <div className="layout__headline headline">{headline}</div>}
      <div className="layout__hero">{hero}</div>
      {footer && <div className="layout__footer">{footer}</div>}
    </div>
  );
}

const Wave = () => (
  <span className="wave" aria-hidden="true">
    <i />
    <i />
    <i />
    <i />
    <i />
  </span>
);

// ---------------------------------------------------------------------------
// 浮動（UI-13）
// ---------------------------------------------------------------------------

function Compact({ view, onAction }: { view: ConversationView; onAction: OnAction }) {
  const { phase, transcript, card, task } = view;
  let orb: Parameters<typeof Orb>[0]["variant"] = "speaking";
  let main: ReactNode = null;
  let sub: ReactNode = null;
  let right: ReactNode = null;

  switch (phase) {
    case "listening":
      orb = "listening";
      main = transcript?.text || "我在聽…";
      sub = "聆聽中";
      break;
    case "thinking":
      orb = "thinking";
      main = transcript?.text || "思考中…";
      sub = "思考中…";
      break;
    case "working":
      orb = "thinking";
      main = task?.title ?? "正在處理…";
      sub = task?.step ?? "處理中";
      if (task?.progress != null) {
        const pct = Math.round(task.progress * 100);
        right = <span className="compact__value">{pct}%</span>;
        sub = (
          <>
            <span className="compact__bar">
              <span style={{ width: `${pct}%` }} />
            </span>
            {task.step}
          </>
        );
      }
      break;
    case "follow_up":
      orb = "follow_up";
      main = "我在這裡";
      sub = "可以繼續說";
      break;
    case "responding":
      switch (card?.kind) {
        case "device":
          main = `${card.device.name}${card.confirmed ? "已設定" : "指令已送出"}`;
          sub = card.confirmed ? (
            <>
              <SuccessBadge />
              設定完成
            </>
          ) : (
            <>
              <Icon name="send" className="icon--accent" />
              等待設備回應
            </>
          );
          right = (
            <span className="compact__device">
              {card.device.type === "air_conditioner" && <Icon name="air_conditioner" className="icon--accent" />}
              <span className="compact__value">{card.primary}</span>
            </span>
          );
          break;
        case "done":
          main = card.title;
          sub = (
            <>
              <SuccessBadge />
              {card.secondary ?? "完成"}
            </>
          );
          right = <span className="compact__value">{card.primary}</span>;
          break;
        case "failure":
          orb = "warning";
          main = card.title;
          sub = card.question;
          right = <ActionBar actions={card.actions} onAction={onAction} />;
          break;
        case "message":
          main = card.text;
          break;
        default:
          break;
      }
      break;
    default:
      return null;
  }

  return (
    <div className="glass compact">
      <Orb variant={orb} size="sm" rings={false} />
      <span className="divider divider--v" />
      <div className="compact__text">
        <div className="compact__main">{main}</div>
        {sub && <div className="compact__sub">{sub}</div>}
      </div>
      {right && (
        <>
          <span className="divider divider--v" />
          <div className="compact__right">{right}</div>
        </>
      )}
    </div>
  );
}
