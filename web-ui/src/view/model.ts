// UiSnapshot → 畫面模型（純函式）。
//
// 畫面完全由 agent 推送的快照決定；這裡只做「該用哪個畫面元件」的對應與防呆，
// 不推論任何狀態（例如不會因為 device 卡就顯示「設定完成」，那由 card.confirmed 決定）。
import type {
  BaseState,
  ConfirmCard,
  DeviceCard,
  ErrorAction,
  ErrorCard,
  InfoCard,
  QuickDoneCard,
  SpeechCard,
  UiSnapshot,
  WeatherBrief,
  WeatherCard,
  WorkingCard,
} from "../protocol";

/** 連線狀態（由連線 hook 提供，不在快照內） */
export type LinkState = "connecting" | "online" | "offline";

/** 對話層要畫的「畫面」；id 對應 UI 選稿編號（見 uiNumber） */
export type Screen =
  | { id: "listening"; transcript: string | null }
  | { id: "thinking"; transcript: string | null }
  | { id: "speech"; card: SpeechCard }
  | { id: "weather"; card: WeatherCard }
  | { id: "info"; card: InfoCard }
  | { id: "quick_done"; card: QuickDoneCard }
  | { id: "device"; card: DeviceCard }
  | { id: "confirm"; card: ConfirmCard }
  | { id: "working"; card: WorkingCard; progress: number | null }
  | { id: "error"; card: ErrorCard; actions: ErrorAction[] }
  | { id: "follow_up" }
  /** phase 需要卡片但 agent 沒給：只顯示光球，不編造文字 */
  | { id: "pending"; phase: "responding" | "confirming" | "working" | "error" };

export type ScreenId = Screen["id"];

export interface LayerView {
  presentation: "expanded" | "compact";
  screen: Screen;
  /** 卡片還在畫面上、但已經在等追問（phase = follow_up）：要讓人看得出麥克風在聽 */
  awaitingFollowUp: boolean;
  /** 「畫面種類」的鍵；只有它改變時才重播進場動畫（字幕更新不重播） */
  key: string;
}

export interface AppView {
  base: BaseState;
  /** null ＝ 只顯示底層 */
  layer: LayerView | null;
  link: LinkState;
  /** 與 agent 斷線（超過寬限期）→ 顯示快取的底層與離線標示 */
  offline: boolean;
  modelOnline: boolean;
  weather: WeatherBrief | null;
}

const DEFAULT_BASE: BaseState = { kind: "standby" };

/** 把 progress 正規化：非數字／NaN → null（UI-12A），否則夾在 0..1（UI-12B） */
export function normalizeProgress(p: unknown): number | null {
  if (typeof p !== "number" || !Number.isFinite(p)) return null;
  return Math.min(1, Math.max(0, p));
}

/** 失敗卡至少要有一個動作（R4）；agent 沒給時補「取消」，避免使用者卡住 */
export function errorActions(card: ErrorCard): ErrorAction[] {
  const valid = (card.actions ?? []).filter((a): a is ErrorAction => a === "retry" || a === "cancel");
  const unique = [...new Set(valid)];
  return unique.length ? unique : ["cancel"];
}

/** 依快照決定對話層畫面；phase = idle 時回傳 null */
export function screenFor(snapshot: UiSnapshot): Screen | null {
  const { phase, card, transcript } = snapshot.conversation;
  if (phase === "idle") return null;

  // 有卡片時以卡片種類為準（卡片是 agent 給的內容，比 phase 更具體）
  if (card) {
    switch (card.kind) {
      case "speech":
        return { id: "speech", card };
      case "weather":
        return { id: "weather", card };
      case "info":
        return { id: "info", card };
      case "quick_done":
        return { id: "quick_done", card };
      case "device":
        return { id: "device", card };
      case "confirm":
        return { id: "confirm", card };
      case "working":
        return { id: "working", card, progress: normalizeProgress(card.progress) };
      case "error":
        return { id: "error", card, actions: errorActions(card) };
    }
  }

  switch (phase) {
    case "listening":
      return { id: "listening", transcript: cleanText(transcript) };
    case "thinking":
      return { id: "thinking", transcript: cleanText(transcript) };
    case "follow_up":
      return { id: "follow_up" };
    case "responding":
    case "confirming":
    case "working":
    case "error":
      return { id: "pending", phase };
  }
  return null;
}

function cleanText(t: string | null | undefined): string | null {
  const s = (t ?? "").trim();
  return s ? s : null;
}

/** 「畫面種類」鍵：同一種畫面內的資料更新（字幕、進度）不重播進場動畫 */
export function screenKey(screen: Screen): string {
  switch (screen.id) {
    case "working":
      return `working:${screen.card.request_id}:${screen.progress === null ? "a" : "b"}`;
    case "confirm":
      return `confirm:${screen.card.request_id}`;
    case "pending":
      return `pending:${screen.phase}`;
    default:
      return screen.id;
  }
}

/** 整體畫面模型 */
export function toAppView(snapshot: UiSnapshot | null, link: LinkState, offline: boolean): AppView {
  const base = snapshot?.base ?? DEFAULT_BASE;
  const status = snapshot?.status;
  let layer: LayerView | null = null;

  // 斷線時不顯示快取的對話層：舊的「聆聽中」「等待確認」會誤導（確認畫面斷線＝取消）
  if (snapshot && !offline) {
    const { presentation } = snapshot.conversation;
    const screen = screenFor(snapshot);
    if (screen && presentation !== "hidden") {
      const awaitingFollowUp = snapshot.conversation.phase === "follow_up" && screen.id !== "follow_up";
      layer = { presentation, screen, awaitingFollowUp, key: `${presentation}:${screenKey(screen)}` };
    }
  }

  return {
    base,
    layer,
    link,
    offline,
    modelOnline: status?.model_online ?? true,
    weather: status?.weather ?? null,
  };
}

/** 畫面對應的選稿編號（demo 面板、除錯標籤用） */
export function uiNumber(view: Pick<AppView, "base" | "layer">): string {
  const { layer, base } = view;
  if (!layer) {
    if (base.kind === "standby") return "UI-02";
    if (base.kind === "home") return "UI-01";
    return `app:${base.app_id}`;
  }
  const n = screenUiNumber(layer.screen);
  return layer.presentation === "compact" ? `UI-13（${n}）` : n;
}

export function screenUiNumber(screen: Screen): string {
  switch (screen.id) {
    case "listening":
      return "UI-03";
    case "thinking":
      return "UI-04";
    case "speech":
      return "UI-05";
    case "weather":
    case "info":
      return "UI-06";
    case "quick_done":
      return "UI-07";
    case "device":
      return "UI-08";
    case "confirm":
      return "UI-09";
    case "error":
      return "UI-10";
    case "follow_up":
      return "UI-11";
    case "working":
      return screen.progress === null ? "UI-12A" : "UI-12B";
    case "pending":
      return `(${screen.phase})`;
  }
}

/** 設備卡底部狀態文字（R1：未確認不得顯示「設定完成」） */
export function deviceStatusText(card: Pick<DeviceCard, "confirmed">): string {
  return card.confirmed ? "設定完成" : "指令已送出";
}

/** 設備數值＋單位，例如 26 + °C → 26°C */
export function deviceValueText(card: Pick<DeviceCard, "value" | "unit">): string {
  return `${card.value}${card.unit ?? ""}`;
}

/** 百分比文字；progress 為 null 時回傳 null（R2：不得假造百分比） */
export function percentText(progress: number | null): string | null {
  return progress === null ? null : `${Math.round(progress * 100)}%`;
}
