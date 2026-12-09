// 通訊協定型別（手寫版），逐欄對應 docs/protocol.md（PROTOCOL_VERSION = 1）。
//
// 協定的唯一來源是 Rust crate `agent/crates/jobs-protocol`。等 agent 匯出
// `protocol/schema/*.schema.json` 後，可執行 `npm run gen:protocol` 產生 `generated.ts`，
// 再把 `index.ts` 改成從 generated 匯出。App 程式碼一律從 `src/protocol` 匯入，不直接匯入本檔。
//
// 欄位一律 snake_case；所有訊息都是 `{ type: "<snake_case>", ... }` 的 tagged union。
// 標示 `?` 的選填欄位，agent 可能省略或送 null，兩者都要能處理（見 README「協定假設」）。

export const PROTOCOL_VERSION = 1;

// ---------------------------------------------------------------------------
// 共用
// ---------------------------------------------------------------------------

export type Role = "body" | "face" | "debug";

export interface Capabilities {
  mic: boolean;
  camera: boolean;
  speaker: boolean;
  touch: boolean;
}

export interface ScreenSize {
  width: number;
  height: number;
}

/** 觸控產生的語意動作（不送座標） */
export type UiAction =
  | "wake"
  | "cancel"
  | "confirm"
  | "reject"
  | "retry"
  | "dismiss"
  | "go_home"
  | "go_standby"
  | "open_app";

/** 四大功能：camera 雲監視器、drive 雲端硬碟、docs 文書處理、home_butler 智慧管家 */
export type AppId = "camera" | "drive" | "docs" | "home_butler";

/** 圖示語意名稱（sunny、partly_cloudy、rain、alarm、ac…），由 web-ui 對應到圖示；未知名稱顯示通用圖示 */
export type IconName = string;

// ---------------------------------------------------------------------------
// Client → Agent
// ---------------------------------------------------------------------------

export interface HelloMessage {
  type: "hello";
  protocol: number;
  role: Role;
  device_id: string;
  capabilities: Capabilities;
  screen?: ScreenSize;
}

export interface PingMessage {
  type: "ping";
  /** 毫秒 */
  t: number;
}

export interface UserTextMessage {
  type: "user_text";
  text: string;
}

export interface UiActionMessage {
  type: "ui_action";
  action: UiAction;
  request_id?: string;
  /** action = open_app 時必填 */
  app_id?: AppId;
}

export interface AudioStartMessage {
  type: "audio_start";
  stream_id: string;
  sample_rate: number; // 16000
  channels: number; // 1
  encoding: "pcm_s16le";
}

export type AudioEndReason = "vad" | "manual" | "timeout";

export interface AudioEndMessage {
  type: "audio_end";
  stream_id: string;
  reason: AudioEndReason;
}

export interface PlaybackDoneMessage {
  type: "playback_done";
  utterance_id: string;
}

export type ClientMessage =
  | HelloMessage
  | PingMessage
  | UserTextMessage
  | UiActionMessage
  | AudioStartMessage
  | AudioEndMessage
  | PlaybackDoneMessage;

// ---------------------------------------------------------------------------
// Agent → Client
// ---------------------------------------------------------------------------

export interface WelcomeMessage {
  type: "welcome";
  protocol: number;
  session_id: string;
  agent_version: string;
  ui: UiSnapshot;
}

export interface UiMessage {
  type: "ui";
  ui: UiSnapshot;
}

export interface PongMessage {
  type: "pong";
  t: number;
}

export interface CaptureMessage {
  type: "capture";
  mic: boolean;
  camera: boolean;
  camera_interval_ms?: number | null;
}

export interface PlayAudioMessage {
  type: "play_audio";
  utterance_id: string;
  /** agent 上的相對路徑，例如 /api/tts/{utterance_id} */
  url: string;
  text: string;
}

export interface StopAudioMessage {
  type: "stop_audio";
}

export interface ErrorMessage {
  type: "error";
  code: string;
  message: string;
}

export type AgentMessage =
  | WelcomeMessage
  | UiMessage
  | PongMessage
  | CaptureMessage
  | PlayAudioMessage
  | StopAudioMessage
  | ErrorMessage;

// ---------------------------------------------------------------------------
// UiSnapshot
// ---------------------------------------------------------------------------

export type BaseState = { kind: "standby" } | { kind: "home" } | { kind: "app"; app_id: AppId };

export type Phase =
  | "idle"
  | "listening"
  | "thinking"
  | "responding"
  | "confirming"
  | "working"
  | "error"
  | "follow_up";

export type Presentation = "hidden" | "expanded" | "compact";

export interface Conversation {
  phase: Phase;
  presentation: Presentation;
  /** 聆聽／思考時的字幕（使用者說的話） */
  transcript: string | null;
  card: Card | null;
}

export interface WeatherBrief {
  temp_c: number;
  condition: string;
  icon: IconName;
}

export interface Status {
  agent_online: boolean;
  /** model-server／雲端模型可用 */
  model_online: boolean;
  /** 待機畫面用，可為 null */
  weather: WeatherBrief | null;
}

export interface UiSnapshot {
  base: BaseState;
  conversation: Conversation;
  status: Status;
}

// ---------------------------------------------------------------------------
// Card（以 kind 區分）
// ---------------------------------------------------------------------------

/** UI-05 沉浸式回答 */
export interface SpeechCard {
  kind: "speech";
  text: string;
}

/** UI-06 資訊式回答（天氣） */
export interface WeatherCard {
  kind: "weather";
  location: string;
  /** 例如「明日天氣」 */
  day_label: string;
  temp_c: number;
  condition: string;
  icon: IconName;
  rain_pct?: number | null;
  wind_kmh?: number | null;
  humidity_pct?: number | null;
  summary: string;
}

export interface InfoItem {
  label: string;
  value: string;
}

/** UI-06 泛用版 */
export interface InfoCard {
  kind: "info";
  title: string;
  body: string;
  items?: InfoItem[] | null;
  summary?: string | null;
}

export type QuickDoneIcon = "alarm" | "check" | "timer" | "reminder";

/** UI-07 簡短任務完成 */
export interface QuickDoneCard {
  kind: "quick_done";
  /** 例如「鬧鐘已設定」 */
  title: string;
  /** 例如「07:00」 */
  value: string;
  /** 例如「明天早上」 */
  caption?: string | null;
  icon: QuickDoneIcon;
}

export type DeviceIcon = "ac" | "light" | "fan" | "tv" | "generic";

export interface DeviceAttr {
  icon: IconName;
  label: string;
}

/** UI-08 / UI-13 設備控制結果。confirmed=false 顯示「指令已送出」，不得顯示「設定完成」 */
export interface DeviceCard {
  kind: "device";
  room: string;
  device: string;
  device_icon: DeviceIcon;
  value: string;
  unit?: string | null;
  attrs?: DeviceAttr[] | null;
  confirmed: boolean;
  summary: string;
}

/** UI-09 等待確認；逾時／斷線＝取消 */
export interface ConfirmCard {
  kind: "confirm";
  request_id: string;
  question: string;
  detail?: string | null;
  icon?: IconName | null;
  confirm_label: string;
  cancel_label: string;
  timeout_s: number;
}

/** UI-12A（progress=null）／UI-12B（progress 0–1）。不得假造百分比 */
export interface WorkingCard {
  kind: "working";
  request_id: string;
  title: string;
  step: string;
  progress: number | null;
  cancellable: boolean;
}

export type ErrorAction = "retry" | "cancel";

/** UI-10 任務失敗；至少一個動作 */
export interface ErrorCard {
  kind: "error";
  request_id?: string | null;
  title: string;
  reason: string;
  actions: ErrorAction[];
}

export type Card =
  | SpeechCard
  | WeatherCard
  | InfoCard
  | QuickDoneCard
  | DeviceCard
  | ConfirmCard
  | WorkingCard
  | ErrorCard;

export type CardKind = Card["kind"];
