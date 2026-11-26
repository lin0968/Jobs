/* 此檔案由 protocol/scripts/gen-ts.mjs 自動產生，請勿手動修改。 */

export type HardwareCommand = LedCommand | MotionCommand | StopCommand;
export type Type = "led";
/**
 * 燈條/燈號 id，all 代表全部
 */
export type Target = string;
export type Color = string;
export type Brightness = number;
export type LedPattern = "solid" | "breathe" | "blink" | "off";
export type Type1 = "motion";
/**
 * 部位 id，例如 head、arm_left（依實際機構定義）
 */
export type Part = string;
/**
 * 動作名稱，例如 nod、shake、wave、rest
 */
export type Action = string;
export type Speed = number;
export type Type2 = "stop";

export interface LedCommand {
  type: Type;
  target: Target;
  color: Color;
  brightness: Brightness;
  pattern: LedPattern;
}
export interface MotionCommand {
  type: Type1;
  part: Part;
  action: Action;
  speed: Speed;
}
/**
 * 緊急停止所有動作。
 */
export interface StopCommand {
  type: Type2;
}
