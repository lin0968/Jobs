// AI 光球：所有對話狀態的核心視覺。純 CSS 漸層＋動畫（styles/orb.css），不用影片或大圖。
// 聆聽時波紋幅度讀取 CSS 變數 --mic-level（由 MediaController 寫入，不觸發 React 重繪）。
import { Icon } from "./icons";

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

const ICON: Partial<Record<OrbVariant, string>> = {
  success: "check",
  question: "question",
  warning: "alert",
  working: "refresh",
};

interface Props {
  variant: OrbVariant;
  size?: "xl" | "lg" | "md" | "sm" | "xs";
  /** 背後的同心橢圓波紋 */
  rings?: boolean;
  /** 點光球（喚醒／打斷）；有值時光球為按鈕 */
  onTap?: () => void;
  label?: string;
}

export function Orb({ variant, size = "lg", rings = true, onTap, label }: Props) {
  const icon = ICON[variant];
  const cls = `orb orb--${variant} orb--${size}${onTap ? " orb--button" : ""}`;
  const inner = (
    <>
      {rings && (
        <span className="orb__rings" aria-hidden="true">
          <i />
          <i />
          <i />
          <i />
        </span>
      )}
      <span className="orb__ball" aria-hidden="true">
        <span className="orb__core" />
        <span className="orb__swirl" />
        <span className="orb__glint" />
        <span className="orb__shine" />
        {icon && <Icon name={icon} className="orb__icon" />}
      </span>
    </>
  );
  if (!onTap) return <span className={cls}>{inner}</span>;
  return (
    <button
      type="button"
      className={cls}
      aria-label={label ?? "喚醒"}
      onClick={(e) => {
        e.stopPropagation();
        onTap();
      }}
    >
      {inner}
    </button>
  );
}
