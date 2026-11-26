// AI 光球：所有對話狀態的核心視覺。純 CSS 實作（見 styles/orb.css），不用影片或大圖。
import { Icon } from "./Icon";

export type OrbVariant =
  | "idle"
  | "listening"
  | "thinking"
  | "working"
  | "speaking"
  | "follow_up"
  | "success"
  | "question"
  | "warning"
  | "offline";

const ICON: Partial<Record<OrbVariant, "check" | "question" | "alert" | "refresh">> = {
  success: "check",
  question: "question",
  warning: "alert",
  working: "refresh",
};

interface Props {
  variant: OrbVariant;
  size?: "xl" | "lg" | "md" | "sm" | "xs";
  /** 顯示背後的同心波紋 */
  rings?: boolean;
}

export function Orb({ variant, size = "lg", rings = true }: Props) {
  const icon = ICON[variant];
  return (
    <div className={`orb orb--${variant} orb--${size}`} aria-hidden="true">
      {rings && (
        <div className="orb__rings">
          <span />
          <span />
          <span />
        </div>
      )}
      <div className="orb__ball">
        {!icon && <div className="orb__swirl" />}
        <div className="orb__shine" />
        {icon && <Icon name={icon} className="orb__icon" />}
      </div>
    </div>
  );
}
