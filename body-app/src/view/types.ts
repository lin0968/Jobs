// 對話層的「畫面模型」（view model）。
//
// 這些型別對應 docs/ui/body-ui-spec.md §4、§7 的協定擴充提案。
// 協定尚未擴充前，先在 body-app 本地定義，由假資料（demo）或 fromSnapshot() 產生；
// protocol/ 擴充落地後，應改為直接使用 @jarvis/protocol 產生的型別並刪除此檔重複部分。

/** 對話階段（spec §2.1） */
export type Phase =
  | "idle"
  | "listening"
  | "thinking"
  | "working"
  | "responding"
  | "confirming"
  | "follow_up"
  | "sleeping";

/** 圖示 key，由前端圖示庫（ui/Icon.tsx）解析 */
export type IconKey =
  | "location"
  | "rain"
  | "wind"
  | "humidity"
  | "alarm"
  | "calendar"
  | "snowflake"
  | "fan"
  | "home"
  | "home_power"
  | "document"
  | "report"
  | "pencil"
  | "air_conditioner"
  | "send";

export interface UiAction {
  id: "confirm" | "cancel" | "retry" | "dismiss";
  label: string;
  style: "primary" | "secondary";
}

/** UI-05 沉浸式回答 */
export interface MessageCard {
  kind: "message";
  text: string;
}

/** UI-06 資訊式回答 */
export interface InfoCard {
  kind: "info";
  template: "weather" | "generic";
  title: string;
  icon?: IconKey;
  primary: string;
  secondary?: string;
  /** 天氣圖 key（template = weather） */
  visual?: "sunny" | "partly_cloudy" | "cloudy" | "rainy";
  stats?: { icon: IconKey; label: string; value: string }[];
  summary?: string;
}

/** UI-07 簡短任務完成 */
export interface DoneCard {
  kind: "done";
  title: string;
  icon: IconKey;
  primary: string;
  secondary?: string;
}

/** UI-08 功能式任務完成 */
export interface DeviceCard {
  kind: "device";
  device: { id: string; name: string; type: "air_conditioner" | "generic" };
  primary: string;
  attributes?: { icon: IconKey; label: string }[];
  /** R1：true 才能顯示「設定完成」；false 顯示「指令已送出」 */
  confirmed: boolean;
}

/** UI-10 任務失敗 */
export interface FailureCard {
  kind: "failure";
  icon?: IconKey;
  title: string;
  question?: string;
  /** R4：至少一個 */
  actions: UiAction[];
}

/** UI-09 等待確認 */
export interface ConfirmCard {
  kind: "confirm";
  icon?: IconKey;
  question: string;
  actions: UiAction[];
}

export type Card = MessageCard | InfoCard | DoneCard | DeviceCard | FailureCard | ConfirmCard;

/** UI-12A / UI-12B */
export interface Task {
  id: string;
  title: string;
  step?: string;
  icon?: IconKey;
  /** R2：null → 不確定進度（12A）；0~1 → 12B */
  progress: number | null;
  cancellable: boolean;
}

export interface ConversationView {
  /** 每次變更遞增；用來重置自動收起等前端計時 */
  revision: number;
  phase: Phase;
  transcript?: { text: string; final: boolean };
  card?: Card;
  task?: Task;
}

/** 底層（每台裝置自己的導覽狀態，不進協定） */
export type AppId = "monitor" | "drive" | "docs" | "butler";
export type BaseView = { kind: "standby" } | { kind: "home" } | { kind: "app"; app: AppId };

/** 面板快取資料（待機畫面用；協定尚未定義，live 模式目前為 null） */
export interface PanelData {
  weather: { temp: string; text: string; visual: NonNullable<InfoCard["visual"]> } | null;
}
