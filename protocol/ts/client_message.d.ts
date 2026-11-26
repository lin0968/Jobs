/* 此檔案由 protocol/scripts/gen-ts.mjs 自動產生，請勿手動修改。 */

export type ClientMessage = HelloMessage | TouchMessage | TextInputMessage | PingMessage;
export type Type = "hello";
/**
 * 連線到 core 的客戶端角色。
 */
export type ClientRole = "face" | "body" | "debug";
export type ProtocolVersion = number;
export type DeviceName = string | null;
export type Type1 = "touch";
export type TouchGesture =
  "tap" | "double_tap" | "long_press" | "swipe_left" | "swipe_right" | "swipe_up" | "swipe_down";
export type X = number;
export type Y = number;
/**
 * 被觸控的 UI 元件 id（若有）
 */
export type Target = string | null;
export type Type2 = "text_input";
export type Text = string;
export type Type3 = "ping";
export type Nonce = string | null;

/**
 * 連線後第一個訊息，宣告身分。
 */
export interface HelloMessage {
  type: Type;
  role: ClientRole;
  protocol_version: ProtocolVersion;
  device_name: DeviceName;
}
/**
 * 觸控事件。座標為 0~1 的相對位置。
 */
export interface TouchMessage {
  type: Type1;
  gesture: TouchGesture;
  x: X;
  y: Y;
  target: Target;
}
/**
 * 文字輸入（例如平板上打字，或前端已完成的語音辨識結果）。
 */
export interface TextInputMessage {
  type: Type2;
  text: Text;
}
export interface PingMessage {
  type: Type3;
  nonce: Nonce;
}
