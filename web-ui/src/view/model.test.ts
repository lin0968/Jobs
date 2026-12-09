import { describe, expect, it } from "vitest";
import { CARDS, SCREENS, snap } from "../demo/fixtures";
import type { UiSnapshot } from "../protocol";
import {
  deviceStatusText,
  deviceValueText,
  errorActions,
  normalizeProgress,
  percentText,
  screenFor,
  toAppView,
  uiNumber,
} from "./model";

const home = { kind: "home" } as const;
const camera = { kind: "app", app_id: "camera" } as const;

describe("screenFor", () => {
  it("idle 沒有對話層", () => {
    expect(screenFor(snap(home))).toBeNull();
  });

  it("listening / thinking 帶字幕，空白字幕視為 null", () => {
    expect(screenFor(snap(home, "listening", { transcript: "幫我打開客廳冷氣" }))).toEqual({
      id: "listening",
      transcript: "幫我打開客廳冷氣",
    });
    expect(screenFor(snap(home, "thinking", { transcript: "   " }))).toEqual({ id: "thinking", transcript: null });
  });

  it("卡片種類決定畫面", () => {
    expect(screenFor(snap(home, "responding", { card: CARDS.speech }))?.id).toBe("speech");
    expect(screenFor(snap(home, "responding", { card: CARDS.weather }))?.id).toBe("weather");
    expect(screenFor(snap(home, "responding", { card: CARDS.info }))?.id).toBe("info");
    expect(screenFor(snap(home, "responding", { card: CARDS.alarm }))?.id).toBe("quick_done");
    expect(screenFor(snap(home, "responding", { card: CARDS.acSent }))?.id).toBe("device");
    expect(screenFor(snap(home, "confirming", { card: CARDS.confirmAllOff }))?.id).toBe("confirm");
    expect(screenFor(snap(home, "error", { card: CARDS.errorAc }))?.id).toBe("error");
    expect(screenFor(snap(home, "follow_up"))?.id).toBe("follow_up");
  });

  it("需要卡片的 phase 沒有卡片時只顯示 pending，不編造內容", () => {
    expect(screenFor(snap(home, "confirming"))).toEqual({ id: "pending", phase: "confirming" });
    expect(screenFor(snap(home, "responding"))).toEqual({ id: "pending", phase: "responding" });
  });

  it("working：progress null → 12A；數值夾在 0..1 → 12B", () => {
    const a = screenFor(snap(home, "working", { card: CARDS.workingMinutes }));
    expect(a).toMatchObject({ id: "working", progress: null });
    const b = screenFor(snap(home, "working", { card: { ...CARDS.workingReport, progress: 1.7 } }));
    expect(b).toMatchObject({ id: "working", progress: 1 });
    const nan = screenFor(snap(home, "working", { card: { ...CARDS.workingReport, progress: Number.NaN } }));
    expect(nan).toMatchObject({ id: "working", progress: null });
  });
});

describe("toAppView", () => {
  it("沒有快照時顯示待機底層", () => {
    const v = toAppView(null, "connecting", false);
    expect(v.base).toEqual({ kind: "standby" });
    expect(v.layer).toBeNull();
    expect(v.weather).toBeNull();
  });

  it("follow_up 仍帶著卡片時標示正在等追問；一般 follow_up 不標示", () => {
    const withCard = toAppView(snap(home, "follow_up", { card: CARDS.acConfirmed }), "online", false);
    expect(withCard.layer?.screen.id).toBe("device");
    expect(withCard.layer?.awaitingFollowUp).toBe(true);
    const plain = toAppView(snap(home, "follow_up"), "online", false);
    expect(plain.layer?.screen.id).toBe("follow_up");
    expect(plain.layer?.awaitingFollowUp).toBe(false);
    const responding = toAppView(snap(home, "responding", { card: CARDS.acConfirmed }), "online", false);
    expect(responding.layer?.awaitingFollowUp).toBe(false);
  });

  it("presentation 由 agent 決定（compact / expanded / hidden）", () => {
    const c = toAppView(snap(camera, "responding", { card: CARDS.acConfirmed }), "online", false);
    expect(c.layer?.presentation).toBe("compact");
    const e = toAppView(snap(camera, "confirming", { card: CARDS.confirmAllOff, presentation: "expanded" }), "online", false);
    expect(e.layer?.presentation).toBe("expanded");
    const h = toAppView(snap(home, "responding", { card: CARDS.speech, presentation: "hidden" }), "online", false);
    expect(h.layer).toBeNull();
  });

  it("斷線時保留快取底層，但不顯示對話層", () => {
    const s = snap(home, "confirming", { card: CARDS.confirmAllOff });
    const v = toAppView(s, "offline", true);
    expect(v.base).toEqual(home);
    expect(v.layer).toBeNull();
    expect(v.offline).toBe(true);
    expect(v.weather?.temp_c).toBe(26);
  });

  it("model_online 與天氣來自快照 status", () => {
    const s: UiSnapshot = { ...snap(home), status: { agent_online: true, model_online: false, weather: null } };
    const v = toAppView(s, "online", false);
    expect(v.modelOnline).toBe(false);
    expect(v.weather).toBeNull();
  });

  it("字幕更新不改變 key，畫面種類改變才改變", () => {
    const a = toAppView(snap(home, "listening", { transcript: "幫" }), "online", false);
    const b = toAppView(snap(home, "listening", { transcript: "幫我打開" }), "online", false);
    const c = toAppView(snap(home, "thinking", { transcript: "幫我打開" }), "online", false);
    expect(a.layer?.key).toBe(b.layer?.key);
    expect(b.layer?.key).not.toBe(c.layer?.key);
  });
});

describe("誠實規則", () => {
  it("R1：device.confirmed=false 顯示「指令已送出」", () => {
    expect(deviceStatusText(CARDS.acSent)).toBe("指令已送出");
    expect(deviceStatusText(CARDS.acConfirmed)).toBe("設定完成");
    expect(deviceValueText(CARDS.acConfirmed)).toBe("26°C");
    expect(deviceValueText({ value: "開", unit: null })).toBe("開");
  });

  it("R2：progress null 沒有百分比", () => {
    expect(percentText(null)).toBeNull();
    expect(percentText(0.724)).toBe("72%");
    expect(normalizeProgress(undefined)).toBeNull();
    expect(normalizeProgress(-1)).toBe(0);
  });

  it("R4：失敗卡至少一個動作，過濾未知與重複", () => {
    expect(errorActions({ ...CARDS.errorAc, actions: [] })).toEqual(["cancel"]);
    expect(errorActions({ ...CARDS.errorAc, actions: ["retry", "retry", "bogus" as never] })).toEqual(["retry"]);
  });
});

describe("選稿對照", () => {
  it("14 張選稿 fixture 對應到正確的 UI 編號", () => {
    const expected: Record<string, string> = {
      "ui-01": "UI-01",
      "ui-02": "UI-02",
      "ui-03": "UI-03",
      "ui-04": "UI-04",
      "ui-05": "UI-05",
      "ui-06": "UI-06",
      "ui-07": "UI-07",
      "ui-08": "UI-08",
      "ui-09": "UI-09",
      "ui-10": "UI-10",
      "ui-11": "UI-11",
      "ui-12a": "UI-12A",
      "ui-12b": "UI-12B",
      "ui-13": "UI-13（UI-08）",
    };
    for (const [id, n] of Object.entries(expected)) {
      const s = SCREENS.find((x) => x.id === id)!;
      expect(uiNumber(toAppView(s.snapshot, "online", false)), id).toBe(n);
    }
  });
});
