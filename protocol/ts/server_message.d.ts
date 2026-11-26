/* 此檔案由 protocol/scripts/gen-ts.mjs 自動產生，請勿手動修改。 */

export type ServerMessage = WelcomeMessage | StateMessage | PongMessage | ErrorMessage;
export type Type = "welcome";
export type ClientId = string;
export type ProtocolVersion = number;
/**
 * 每次狀態變更遞增，用於前端判斷新舊
 */
export type Revision = number;
/**
 * 機器人的全域狀態，由 core 維護並廣播。
 */
export type RobotState = "idle" | "listening" | "thinking" | "speaking" | "sleeping" | "error";
/**
 * 臉部表情。
 */
export type Emotion = "neutral" | "happy" | "sad" | "surprised" | "angry" | "sleepy" | "thinking" | "confused";
/**
 * 目前顯示/說出的文字（字幕）
 */
export type Caption = string;
export type UpdatedAt = string;
export type Type1 = "state";
export type Type2 = "pong";
export type Nonce = string | null;
export type Type3 = "error";
export type Code = string;
export type Message = string;

/**
 * 回應 hello，附上目前狀態快照。
 */
export interface WelcomeMessage {
  type: Type;
  client_id: ClientId;
  protocol_version: ProtocolVersion;
  snapshot: RobotSnapshot;
}
/**
 * 機器人當前完整狀態。前端只要拿到最新快照就能正確渲染。
 */
export interface RobotSnapshot {
  revision: Revision;
  state: RobotState;
  emotion: Emotion;
  caption: Caption;
  updated_at: UpdatedAt;
}
/**
 * 狀態變更廣播。
 */
export interface StateMessage {
  type: Type1;
  snapshot: RobotSnapshot;
}
export interface PongMessage {
  type: Type2;
  nonce: Nonce;
}
export interface ErrorMessage {
  type: Type3;
  code: Code;
  message: Message;
}
