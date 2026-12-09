// 假快照：14 張選稿畫面與報告情境 A–D（PDF p.18–21）。demo 模式與單元測試共用。
// 所有資料都符合 docs/protocol.md 的 UiSnapshot 格式，可直接當作 agent 推送的內容。
import type { AppId, BaseState, Card, Conversation, Phase, Presentation, UiSnapshot } from "../protocol";

export const DEMO_WEATHER = { temp_c: 26, condition: "晴時多雲", icon: "partly_cloudy" } as const;

const STANDBY: BaseState = { kind: "standby" };
const HOME: BaseState = { kind: "home" };
const app = (app_id: AppId): BaseState => ({ kind: "app", app_id });

export function snap(
  base: BaseState,
  phase: Phase = "idle",
  opts: { card?: Card | null; transcript?: string | null; presentation?: Presentation } = {},
): UiSnapshot {
  const presentation: Presentation =
    opts.presentation ?? (phase === "idle" ? "hidden" : base.kind === "app" ? "compact" : "expanded");
  const conversation: Conversation = {
    phase,
    presentation,
    transcript: opts.transcript ?? null,
    card: opts.card ?? null,
  };
  return { base, conversation, status: { agent_online: true, model_online: true, weather: { ...DEMO_WEATHER } } };
}

// ---------------------------------------------------------------------------
// 卡片
// ---------------------------------------------------------------------------

export const CARDS = {
  speech: { kind: "speech", text: "好的，沒問題！" },
  weather: {
    kind: "weather",
    location: "高雄",
    day_label: "明日天氣",
    temp_c: 26,
    condition: "晴時多雲",
    icon: "partly_cloudy",
    rain_pct: 10,
    wind_kmh: 12,
    humidity_pct: 68,
    summary: "明天天氣不錯，適合外出。",
  },
  info: {
    kind: "info",
    title: "今日行程",
    body: "今天有 3 個行程，下一個是 14:00 的產品會議。",
    items: [
      { label: "10:00", value: "晨會" },
      { label: "14:00", value: "產品會議" },
      { label: "19:30", value: "健身" },
    ],
    summary: "下午兩點有產品會議。",
  },
  alarm: { kind: "quick_done", title: "鬧鐘已設定", value: "07:00", caption: "明天早上", icon: "alarm" },
  acConfirmed: {
    kind: "device",
    room: "客廳",
    device: "冷氣",
    device_icon: "ac",
    value: "26",
    unit: "°C",
    attrs: [
      { icon: "snowflake", label: "冷房模式" },
      { icon: "fan", label: "自動風量" },
    ],
    confirmed: true,
    summary: "客廳冷氣已設定",
  },
  acSent: {
    kind: "device",
    room: "客廳",
    device: "冷氣",
    device_icon: "ac",
    value: "26",
    unit: "°C",
    attrs: [
      { icon: "snowflake", label: "冷房模式" },
      { icon: "fan", label: "自動風量" },
    ],
    confirmed: false,
    summary: "客廳冷氣指令已送出",
  },
  confirmAllOff: {
    kind: "confirm",
    request_id: "req-all-off",
    question: "確定要關閉所有家電嗎？",
    detail: null,
    icon: "home_power",
    confirm_label: "確認",
    cancel_label: "取消",
    timeout_s: 15,
  },
  errorAc: {
    kind: "error",
    request_id: "req-ac",
    title: "冷氣暫時無法連線",
    reason: "設備沒有回應，要再試一次嗎？",
    actions: ["retry", "cancel"],
  },
  workingMinutes: {
    kind: "working",
    request_id: "req-minutes",
    title: "正在整理會議紀錄",
    step: "正在整理會議紀錄",
    progress: null,
    cancellable: false,
  },
  workingReport: {
    kind: "working",
    request_id: "req-report",
    title: "正在製作研究報告",
    step: "正在撰寫報告內容",
    progress: 0.72,
    cancellable: true,
  },
} satisfies Record<string, Card>;

// ---------------------------------------------------------------------------
// 14 張選稿＋補充畫面
// ---------------------------------------------------------------------------

export interface DemoScreen {
  id: string;
  label: string;
  snapshot: UiSnapshot;
  /** 補充畫面（選稿沒有、規格補上的狀態） */
  extra?: boolean;
  /** 模擬斷線 */
  offline?: boolean;
}

export const SCREENS: DemoScreen[] = [
  { id: "ui-01", label: "UI-01 主畫面", snapshot: snap(HOME) },
  { id: "ui-02", label: "UI-02 待機", snapshot: snap(STANDBY) },
  { id: "ui-03", label: "UI-03 聆聽中", snapshot: snap(STANDBY, "listening", { transcript: "幫我打開客廳冷氣" }) },
  { id: "ui-04", label: "UI-04 思考中", snapshot: snap(STANDBY, "thinking", { transcript: "幫我打開客廳冷氣" }) },
  { id: "ui-05", label: "UI-05 沉浸式回答", snapshot: snap(STANDBY, "responding", { card: CARDS.speech }) },
  { id: "ui-06", label: "UI-06 資訊式回答", snapshot: snap(STANDBY, "responding", { card: CARDS.weather }) },
  { id: "ui-07", label: "UI-07 簡短任務完成", snapshot: snap(STANDBY, "responding", { card: CARDS.alarm }) },
  { id: "ui-08", label: "UI-08 功能式任務完成", snapshot: snap(HOME, "responding", { card: CARDS.acConfirmed }) },
  { id: "ui-09", label: "UI-09 等待確認", snapshot: snap(HOME, "confirming", { card: CARDS.confirmAllOff }) },
  { id: "ui-10", label: "UI-10 任務失敗", snapshot: snap(HOME, "error", { card: CARDS.errorAc }) },
  { id: "ui-11", label: "UI-11 等待繼續對話", snapshot: snap(STANDBY, "follow_up") },
  { id: "ui-12a", label: "UI-12A 簡易任務執行", snapshot: snap(HOME, "working", { card: CARDS.workingMinutes }) },
  { id: "ui-12b", label: "UI-12B 長時間任務執行", snapshot: snap(HOME, "working", { card: CARDS.workingReport }) },
  { id: "ui-13", label: "UI-13 浮動式對話", snapshot: snap(app("camera"), "responding", { card: CARDS.acConfirmed }) },
  // ---- 補充 ----
  { id: "x-08-sent", label: "UI-08 指令已送出（未確認）", extra: true, snapshot: snap(HOME, "responding", { card: CARDS.acSent }) },
  { id: "x-13-sent", label: "UI-13 指令已送出", extra: true, snapshot: snap(app("camera"), "responding", { card: CARDS.acSent }) },
  { id: "x-13-listen", label: "UI-13 聆聽中（浮動）", extra: true, snapshot: snap(app("camera"), "listening", { transcript: "把冷氣調到 26 度" }) },
  { id: "x-13-error", label: "UI-13 失敗（浮動）", extra: true, snapshot: snap(app("camera"), "error", { card: CARDS.errorAc }) },
  { id: "x-13-work", label: "UI-13 執行中（浮動）", extra: true, snapshot: snap(app("camera"), "working", { card: CARDS.workingReport }) },
  { id: "x-info", label: "UI-06 泛用資訊卡", extra: true, snapshot: snap(STANDBY, "responding", { card: CARDS.info }) },
  { id: "x-app-drive", label: "功能頁：雲端硬碟", extra: true, snapshot: snap(app("drive")) },
  { id: "x-offline", label: "離線（快取＋離線標示）", extra: true, offline: true, snapshot: snap(STANDBY) },
];

// ---------------------------------------------------------------------------
// 情境 A–D（PDF p.18–21）
// ---------------------------------------------------------------------------

export interface ScenarioStep {
  snapshot: UiSnapshot;
  /** 停留時間（ms） */
  ms: number;
  note: string;
}

export interface Scenario {
  id: string;
  label: string;
  steps: ScenarioStep[];
}

export const SCENARIOS: Scenario[] = [
  {
    id: "A",
    label: "情境 A｜查詢明日天氣",
    steps: [
      { snapshot: snap(STANDBY), ms: 2000, note: "UI-02 待機：直接呼叫" },
      { snapshot: snap(STANDBY, "listening", { transcript: "明天高雄天氣如何" }), ms: 2500, note: "UI-03 聆聽" },
      { snapshot: snap(STANDBY, "thinking", { transcript: "明天高雄天氣如何" }), ms: 2000, note: "UI-04 思考" },
      { snapshot: snap(STANDBY, "responding", { card: CARDS.weather }), ms: 4500, note: "UI-06 資訊式回答" },
      { snapshot: snap(STANDBY, "follow_up"), ms: 3000, note: "UI-11 等待繼續對話" },
      { snapshot: snap(STANDBY), ms: 1500, note: "逾時返回待機" },
    ],
  },
  {
    id: "B",
    label: "情境 B｜設定明早鬧鐘",
    steps: [
      { snapshot: snap(STANDBY, "listening", { transcript: "設定明天早上七點的鬧鐘" }), ms: 2500, note: "UI-03 聆聽" },
      { snapshot: snap(STANDBY, "thinking", { transcript: "設定明天早上七點的鬧鐘" }), ms: 2000, note: "UI-04 思考" },
      { snapshot: snap(STANDBY, "responding", { card: CARDS.alarm }), ms: 3500, note: "UI-07 鬧鐘服務確認成功" },
      { snapshot: snap(STANDBY, "follow_up"), ms: 3000, note: "UI-11 等待" },
      { snapshot: snap(STANDBY), ms: 1500, note: "返回待機" },
    ],
  },
  {
    id: "C",
    label: "情境 C｜製作研究報告",
    steps: [
      { snapshot: snap(HOME, "listening", { transcript: "幫我做一份電動車市場的研究報告" }), ms: 2500, note: "UI-03 聆聽" },
      { snapshot: snap(HOME, "thinking", { transcript: "幫我做一份電動車市場的研究報告" }), ms: 2000, note: "UI-04 思考" },
      ...[0.08, 0.31, 0.55, 0.72, 0.9].map((p, i) => ({
        snapshot: snap(HOME, "working", {
          card: {
            ...CARDS.workingReport,
            progress: p,
            step: ["正在蒐集資料", "正在分析市場數據", "正在撰寫報告內容", "正在撰寫報告內容", "正在排版與檢查"][i],
          },
        }),
        ms: 1300,
        note: `UI-12B 長時間執行 ${Math.round(p * 100)}%`,
      })),
      {
        snapshot: snap(HOME, "responding", {
          card: { kind: "speech", text: "研究報告完成了，已存到雲端硬碟。" },
        }),
        ms: 3000,
        note: "UI-05 回報結果",
      },
      { snapshot: snap(HOME, "follow_up"), ms: 3000, note: "UI-11 可接續查看或匯出" },
      { snapshot: snap(HOME), ms: 1500, note: "返回主畫面" },
    ],
  },
  {
    id: "D",
    label: "情境 D｜看監視器時控制冷氣",
    steps: [
      { snapshot: snap(app("camera")), ms: 2000, note: "雲監視器使用中" },
      { snapshot: snap(app("camera"), "listening", { transcript: "把客廳冷氣調到 26 度" }), ms: 2500, note: "UI-13 浮動聆聽" },
      { snapshot: snap(app("camera"), "thinking", { transcript: "把客廳冷氣調到 26 度" }), ms: 1800, note: "UI-13 浮動思考" },
      { snapshot: snap(app("camera"), "responding", { card: CARDS.acSent }), ms: 2200, note: "指令已送出（設備尚未回傳）" },
      { snapshot: snap(app("camera"), "responding", { card: CARDS.acConfirmed }), ms: 3500, note: "UI-13 設備確認後才顯示設定完成" },
      { snapshot: snap(app("camera")), ms: 2000, note: "收起，保留原功能畫面" },
    ],
  },
];

export function findScreen(id: string | null): DemoScreen | undefined {
  return SCREENS.find((s) => s.id === id);
}
