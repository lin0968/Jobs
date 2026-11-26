// 假資料：每個 demo 對應一張選稿（docs/ui/mockups/）或規格補上的狀態。
// 使用方式：http://localhost:5174/body/?demo=ui-03 ；只寫 ?demo 會從第一個開始並顯示切換面板。
import type { BaseView, ConversationView, DeviceCard, PanelData, UiAction } from "../view/types";

export interface DemoScenario {
  id: string;
  label: string;
  base: BaseView;
  view: Omit<ConversationView, "revision">;
  connected?: boolean;
}

/** 選稿上的固定時間 2026-11-26（四）09:41，方便與截圖比對 */
export const DEMO_TIME = new Date(2026, 10, 26, 9, 41);

export const DEMO_PANEL: PanelData = {
  weather: { temp: "26℃", text: "晴時多雲", visual: "partly_cloudy" },
};

export const DEMO_BATTERY = { level: 0.85, charging: false };

const AC_COMMAND = "幫我打開客廳冷氣";
const confirmActions: UiAction[] = [
  { id: "confirm", label: "確認", style: "primary" },
  { id: "cancel", label: "取消", style: "secondary" },
];
const retryActions: UiAction[] = [
  { id: "retry", label: "重新嘗試", style: "primary" },
  { id: "cancel", label: "取消", style: "secondary" },
];
const acCard: DeviceCard = {
  kind: "device",
  device: { id: "ac-living", name: "客廳冷氣", type: "air_conditioner" },
  primary: "26℃",
  attributes: [
    { icon: "snowflake", label: "冷房模式" },
    { icon: "fan", label: "自動風量" },
  ],
  confirmed: true,
};

export const SCENARIOS: DemoScenario[] = [
  { id: "ui-01", label: "UI-01 主畫面", base: { kind: "home" }, view: { phase: "idle" } },
  { id: "ui-02", label: "UI-02 待機畫面", base: { kind: "standby" }, view: { phase: "idle" } },
  {
    id: "ui-03",
    label: "UI-03 聆聽中",
    base: { kind: "standby" },
    view: { phase: "listening", transcript: { text: AC_COMMAND, final: false } },
  },
  {
    id: "ui-04",
    label: "UI-04 思考中",
    base: { kind: "standby" },
    view: { phase: "thinking", transcript: { text: AC_COMMAND, final: true } },
  },
  {
    id: "ui-05",
    label: "UI-05 沉浸式回答",
    base: { kind: "standby" },
    view: { phase: "responding", card: { kind: "message", text: "好的，沒問題！" } },
  },
  {
    id: "ui-06",
    label: "UI-06 資訊式回答",
    base: { kind: "standby" },
    view: {
      phase: "responding",
      card: {
        kind: "info",
        template: "weather",
        title: "高雄・明日天氣",
        icon: "location",
        primary: "26℃",
        secondary: "晴時多雲",
        visual: "partly_cloudy",
        stats: [
          { icon: "rain", label: "降雨機率", value: "10%" },
          { icon: "wind", label: "風速", value: "12 km/h" },
          { icon: "humidity", label: "濕度", value: "68%" },
        ],
        summary: "明天天氣不錯，適合外出。",
      },
    },
  },
  {
    id: "ui-07",
    label: "UI-07 簡短任務完成",
    base: { kind: "standby" },
    view: {
      phase: "responding",
      card: { kind: "done", title: "鬧鐘已設定", icon: "alarm", primary: "07:00", secondary: "明天早上" },
    },
  },
  {
    id: "ui-08",
    label: "UI-08 功能式任務完成",
    base: { kind: "standby" },
    view: { phase: "responding", card: acCard },
  },
  {
    id: "ui-09",
    label: "UI-09 等待確認",
    base: { kind: "standby" },
    view: {
      phase: "confirming",
      card: { kind: "confirm", icon: "home_power", question: "確定要關閉所有家電嗎？", actions: confirmActions },
    },
  },
  {
    id: "ui-10",
    label: "UI-10 任務失敗",
    base: { kind: "standby" },
    view: {
      phase: "responding",
      card: {
        kind: "failure",
        icon: "air_conditioner",
        title: "冷氣暫時無法連線",
        question: "要再試一次嗎？",
        actions: retryActions,
      },
    },
  },
  { id: "ui-11", label: "UI-11 等待繼續對話", base: { kind: "standby" }, view: { phase: "follow_up" } },
  {
    id: "ui-12a",
    label: "UI-12A 簡易任務執行",
    base: { kind: "standby" },
    view: {
      phase: "working",
      task: { id: "t1", title: "正在整理會議紀錄", icon: "document", progress: null, cancellable: true },
    },
  },
  {
    id: "ui-12b",
    label: "UI-12B 長時間任務執行",
    base: { kind: "standby" },
    view: {
      phase: "working",
      task: {
        id: "t2",
        title: "正在製作研究報告",
        step: "正在撰寫報告內容",
        icon: "report",
        progress: 0.72,
        cancellable: true,
      },
    },
  },
  {
    id: "ui-13",
    label: "UI-13 浮動式對話",
    base: { kind: "app", app: "monitor" },
    view: { phase: "responding", card: acCard },
  },
  // ---- 以下為規格補上的狀態（報告未畫） ----
  {
    id: "x-unconfirmed",
    label: "補：設備未回傳（指令已送出）",
    base: { kind: "standby" },
    view: { phase: "responding", card: { ...acCard, confirmed: false } },
  },
  {
    id: "x-compact-listening",
    label: "補：浮動・聆聽中",
    base: { kind: "app", app: "monitor" },
    view: { phase: "listening", transcript: { text: "客廳冷氣調到二十六度", final: false } },
  },
  {
    id: "x-compact-working",
    label: "補：浮動・執行中",
    base: { kind: "app", app: "monitor" },
    view: {
      phase: "working",
      task: { id: "t3", title: "正在製作研究報告", step: "正在撰寫報告內容", icon: "report", progress: 0.72, cancellable: true },
    },
  },
  {
    id: "x-compact-failure",
    label: "補：浮動・失敗",
    base: { kind: "app", app: "monitor" },
    view: {
      phase: "responding",
      card: { kind: "failure", icon: "air_conditioner", title: "冷氣暫時無法連線", question: "要再試一次嗎？", actions: retryActions },
    },
  },
  {
    id: "x-compact-confirm",
    label: "補：功能頁上的確認（改全螢幕）",
    base: { kind: "app", app: "monitor" },
    view: {
      phase: "confirming",
      card: { kind: "confirm", icon: "home_power", question: "確定要關閉所有家電嗎？", actions: confirmActions },
    },
  },
  {
    id: "x-not-heard",
    label: "補：沒聽清楚",
    base: { kind: "standby" },
    view: { phase: "responding", card: { kind: "message", text: "我沒聽清楚，可以再說一次嗎？" } },
  },
  { id: "x-offline", label: "補：大腦離線", base: { kind: "standby" }, view: { phase: "idle" }, connected: false },
  { id: "x-sleeping", label: "補：休眠", base: { kind: "standby" }, view: { phase: "sleeping" } },
];
