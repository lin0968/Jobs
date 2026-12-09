// demo 模式的「假 agent」：不連線，直接提供假快照，並對觸控動作做出簡單反應。
// 回傳與 useAgent 相同的 AgentApi，App 不需要知道自己在 demo 模式。
import { useCallback, useEffect, useRef, useState } from "react";
import type { AgentApi } from "../connection/useAgent";
import type { Card, ClientMessage, Phase, UiSnapshot } from "../protocol";
import { CARDS, findScreen, SCENARIOS, SCREENS, snap, type ScenarioStep } from "./fixtures";

export interface DemoControls {
  screenId: string | null;
  scenarioId: string | null;
  stepIndex: number;
  note: string;
  log: string[];
  selectScreen(id: string): void;
  playScenario(id: string): void;
  stop(): void;
}

const IDLE_MEDIA: AgentApi["media"] = {
  mic: "off",
  streaming: false,
  camera: "off",
  cameraStream: null,
  playing: false,
  problem: null,
  needsTap: false,
};

export function useDemoAgent(initialScreen: string | null): { api: AgentApi; demo: DemoControls } {
  const first = findScreen(initialScreen) ?? SCREENS[0];
  const [snapshot, setSnapshot] = useState<UiSnapshot>(first.snapshot);
  const [offline, setOffline] = useState(!!first.offline);
  const [screenId, setScreenId] = useState<string | null>(first.id);
  const [scenarioId, setScenarioId] = useState<string | null>(null);
  const [stepIndex, setStepIndex] = useState(0);
  const [note, setNote] = useState(first.label);
  const [log, setLog] = useState<string[]>([]);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const current = useRef(snapshot);
  current.current = snapshot;

  const clearTimers = () => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
  };
  useEffect(() => clearTimers, []);

  /** 依序播放一串快照 */
  const run = useCallback((steps: ScenarioStep[], label: string, scenario: string | null) => {
    clearTimers();
    setScenarioId(scenario);
    setScreenId(null);
    setOffline(false);
    let t = 0;
    steps.forEach((s, i) => {
      timers.current.push(
        setTimeout(() => {
          setSnapshot(s.snapshot);
          setStepIndex(i);
          setNote(`${label}：${s.note}`);
        }, t),
      );
      t += s.ms;
    });
    timers.current.push(
      setTimeout(() => {
        setScenarioId(null);
        if (scenario) setNote(`${label}：結束`);
      }, t),
    );
  }, []);

  const selectScreen = useCallback((id: string) => {
    const s = findScreen(id);
    if (!s) return;
    clearTimers();
    setScenarioId(null);
    setScreenId(id);
    setSnapshot(s.snapshot);
    setOffline(!!s.offline);
    setNote(s.label);
    history.replaceState(null, "", `?demo=${id}${location.search.includes("clock=live") ? "&clock=live" : ""}`);
  }, []);

  const playScenario = useCallback(
    (id: string) => {
      const sc = SCENARIOS.find((s) => s.id === id);
      if (sc) run(sc.steps, sc.label, id);
    },
    [run],
  );

  const stop = useCallback(() => {
    clearTimers();
    setScenarioId(null);
  }, []);

  /** 模擬 agent 對 client 訊息的反應 */
  const send = useCallback(
    (msg: ClientMessage): boolean => {
      setLog((l) => [describe(msg), ...l].slice(0, 6));
      const base = current.current.base;
      const s = (phase: Phase, opts?: Parameters<typeof snap>[2]) => snap(base, phase, opts);
      const reply = (text: string): Card => ({ kind: "speech", text });

      if (msg.type === "user_text") {
        run(
          [
            { snapshot: s("thinking", { transcript: msg.text }), ms: 1500, note: "思考中" },
            { snapshot: s("responding", { card: reply(`（demo）你說：「${msg.text}」`) }), ms: 3000, note: "回答" },
            { snapshot: s("follow_up"), ms: 3000, note: "等待繼續對話" },
            { snapshot: s("idle"), ms: 0, note: "返回" },
          ],
          "文字輸入",
          null,
        );
        return true;
      }
      if (msg.type !== "ui_action") return true;

      switch (msg.action) {
        case "wake":
          run(
            [
              { snapshot: s("listening"), ms: 1200, note: "聆聽中" },
              { snapshot: s("listening", { transcript: "現在幾點" }), ms: 1200, note: "聆聽中（字幕）" },
              { snapshot: s("thinking", { transcript: "現在幾點" }), ms: 1500, note: "思考中" },
              { snapshot: s("responding", { card: reply("這是 demo 模式，沒有連接 agent。") }), ms: 3000, note: "回答" },
              { snapshot: s("follow_up"), ms: 3500, note: "等待繼續對話" },
              { snapshot: s("idle"), ms: 0, note: "逾時返回" },
            ],
            "喚醒",
            null,
          );
          break;
        case "open_app":
          if (msg.app_id) run([{ snapshot: snap({ kind: "app", app_id: msg.app_id }), ms: 0, note: `開啟 ${msg.app_id}` }], "開啟功能", null);
          break;
        case "go_home":
          run([{ snapshot: snap({ kind: "home" }), ms: 0, note: "主畫面" }], "go_home", null);
          break;
        case "go_standby":
          run([{ snapshot: snap({ kind: "standby" }), ms: 0, note: "待機" }], "go_standby", null);
          break;
        case "confirm":
          run(
            [
              { snapshot: s("working", { card: { ...CARDS.workingMinutes, title: "正在關閉所有家電", step: "正在關閉所有家電" } }), ms: 2200, note: "UI-12A 執行中" },
              { snapshot: s("responding", { card: reply("已關閉 6 台家電。") }), ms: 2500, note: "回報結果" },
              { snapshot: s("follow_up"), ms: 3000, note: "等待" },
              { snapshot: s("idle"), ms: 0, note: "返回" },
            ],
            "確認",
            null,
          );
          break;
        case "retry":
          run(
            [
              { snapshot: s("working", { card: { ...CARDS.workingMinutes, title: "正在重新連線冷氣", step: "正在重新連線冷氣" } }), ms: 1800, note: "重試中" },
              { snapshot: s("responding", { card: CARDS.acConfirmed }), ms: 3000, note: "設備確認成功" },
              { snapshot: s("follow_up"), ms: 3000, note: "等待" },
              { snapshot: s("idle"), ms: 0, note: "返回" },
            ],
            "重試",
            null,
          );
          break;
        case "reject":
        case "cancel":
          run(
            [
              { snapshot: s("follow_up"), ms: 2500, note: "已取消（不執行）" },
              { snapshot: s("idle"), ms: 0, note: "返回" },
            ],
            "取消",
            null,
          );
          break;
        case "dismiss":
          run([{ snapshot: s("idle"), ms: 0, note: "收起" }], "dismiss", null);
          break;
      }
      return true;
    },
    [run],
  );

  const api: AgentApi = {
    snapshot,
    link: offline ? "offline" : "online",
    offline,
    send,
    media: IDLE_MEDIA,
    userGesture: () => undefined,
    debugInfo: "demo",
  };
  return { api, demo: { screenId, scenarioId, stepIndex, note, log, selectScreen, playScenario, stop } };
}

function describe(m: ClientMessage): string {
  switch (m.type) {
    case "ui_action":
      return `ui_action ${m.action}${m.app_id ? ` app_id=${m.app_id}` : ""}${m.request_id ? ` request_id=${m.request_id}` : ""}`;
    case "user_text":
      return `user_text「${m.text}」`;
    default:
      return m.type;
  }
}
