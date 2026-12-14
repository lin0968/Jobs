import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { AccountContext } from "../auth/AuthGate";
import { memberFetch } from "../auth/session";
import { MicCapture, describeMediaError } from "../capture/MicCapture";
import { Framer, rms } from "../capture/pcm";
import type { AgentApi } from "../connection/useAgent";
import type { WakeAction, WakeRequest, WakeSettings } from "../protocol";
import type { WakeInput, WakeOutput } from "./wake.worker";
import { pronunciation, RECORD_SECONDS, SAMPLE_RATE } from "./audio";

type Stage = "off" | "loading" | "listening" | "recording" | "analyzing" | "checking" | "paused" | "failed";
interface Recording { name: string; slot: number; revision: number }
class Stale extends Error {}

async function request(input?: WakeRequest, signal?: AbortSignal): Promise<WakeSettings> {
  const res = await memberFetch("/api/wake", {
    method: input ? "POST" : "GET", signal,
    headers: input ? { "Content-Type": "application/json" } : {},
    body: input && JSON.stringify(input),
  });
  if (res.status === 409) throw new Stale("其他裝置已變更設定，請重新確認");
  const data = await res.json();
  if (!res.ok) throw new Error(data.message || "無法讀取喚醒設定");
  return data;
}

function message(e: unknown) {
  return e instanceof Error && !(e instanceof TypeError) ? e.message : "連線中斷，請稍後重試";
}

export const WakeContext = createContext<ReturnType<typeof useWake> | null>(null);

export function useWake(api: AgentApi) {
  const username = useContext(AccountContext);
  const key = "ssun.wake.v1." + username;
  const [enabled, setEnabled] = useState(() => {
    try { return !!username && localStorage.getItem(key) === "1"; } catch { return false; }
  });
  const [prefs, setPrefs] = useState<WakeSettings>();
  const [record, setRecord] = useState<Recording | null>(null);
  const [stage, setStage] = useState<Stage>("off");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [meter, setMeter] = useState({ progress: 0, level: 0 });
  const [retry, setRetry] = useState(0);
  const [visible, setVisible] = useState(!document.hidden);
  const [ready, setReady] = useState<Worker | null>(null);
  const engine = useRef<Worker | null>(null);
  const [warm, setWarm] = useState(false);
  const send = useRef(api.send);
  send.current = api.send;
  const online = api.link === "online" && !!username;
  const available = online && visible && api.snapshot?.conversation.phase === "idle" &&
    api.media.mic === "off" && !api.media.playing;
  const keyword = prefs?.keyword;
  const revision = prefs?.revision;
  const hasPrints = !!prefs?.prints.length;
  const foreground = online && visible;
  const running = (enabled || !!record) && !!keyword && (foreground || warm);
  const needSpeaker = hasPrints || !!record;

  const accept = useCallback((value: WakeSettings) => {
    setPrefs((old) => old && old.revision >= value.revision ? old : value);
  }, []);
  const refresh = useCallback(async () => {
    try { accept(await request()); } catch (e) { setError(message(e)); }
  }, [accept]);

  useEffect(() => {
    const onChange = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, []);

  useEffect(() => {
    if (!online || !visible) return;
    void refresh();
    if (!enabled) return;
    const timer = window.setInterval(refresh, 30000);
    return () => clearInterval(timer);
  }, [online, visible, enabled, refresh, retry]);

  const toggle = (on: boolean) => {
    setEnabled(on);
    setNotice("");
    setError("");
    try { localStorage.setItem(key, on ? "1" : "0"); } catch { /* 私密瀏覽只記到離開分頁 */ }
  };

  const save = useCallback(async (rev: number, action: WakeAction, success: string) => {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      if (action.type === "set_keyword") await pronunciation(action.keyword);
      accept(await request({ revision: rev, action }));
      setNotice(success);
      return true;
    } catch (e) {
      if (e instanceof Stale) await refresh();
      setError(message(e));
      return false;
    } finally {
      setBusy(false);
    }
  }, [refresh, accept]);

  const cancel = useCallback(() => setRecord(null), []);
  const start = (slot: number, name: string) => {
    if (!available || revision === undefined || busy) return;
    setMeter({ progress: 0, level: 0 });
    setError("");
    setNotice("");
    setRecord({ slot, name, revision });
  };
  const restart = () => { setError(""); setNotice(""); setRetry((n) => n + 1); };

  // 短暫切換分頁或斷線時立即停止收音、重設音訊，避免回來又重新下載模型。
  // 長時間離開則釋放 Worker。關閉功能與登出不套用寬限時間。
  useEffect(() => {
    if (!enabled || foreground) { setWarm(enabled && foreground); return; }
    const timer = window.setTimeout(() => setWarm(false), 90000);
    return () => clearTimeout(timer);
  }, [enabled, foreground]);

  // 待機和對話共用已載入的引擎。
  useEffect(() => {
    if (!running) { setStage(enabled ? "paused" : "off"); return; }
    let live = true;
    const worker = new Worker(new URL("./wake.worker.ts", import.meta.url), { type: "module" });
    engine.current = worker;
    setStage("loading");
    const fail = (reason: string) => {
      if (!live) return;
      setError(reason);
      setReady(null);
      setStage("failed");
      setRecord(null);
      worker.terminate();
    };
    worker.onerror = () => fail("語音引擎無法啟動，請重新整理或更新瀏覽器");
    worker.onmessage = ({ data }: MessageEvent<WakeOutput>) => {
      if (data.type === "error") fail(data.message);
      if (data.type === "ready" && live) setReady(worker);
    };
    void (async () => {
      const tokens = enabled && keyword ? await pronunciation(keyword) : [];
      if (live) worker.postMessage({ type: "init", tokens, speaker: needSpeaker } satisfies WakeInput);
    })().catch((e) => fail(message(e)));
    return () => { live = false; engine.current = null; setReady(null); worker.terminate(); };
  }, [running, enabled, keyword, needSpeaker, retry]);

  useEffect(() => {
    if (record && (!available || record.revision !== revision)) {
      setRecord(null);
      setError("錄製已中斷，請重新開始");
    }
  }, [available, record, revision]);

  useEffect(() => {
    if (!ready || ready !== engine.current || !running || !keyword || revision === undefined) return;
    if (!available) { setStage("paused"); return; }
    let live = true;
    let checking = false;
    let pending = 0;
    let lastSample = Date.now();
    let verification: AbortController | undefined;
    const session = new Framer(1600);
    const clip = record ? new Float32Array(RECORD_SECONDS * SAMPLE_RATE) : null;
    let pos = 0;
    let warmup = record ? 8 : 0;
    const fail = (reason: string) => {
      if (!live) return;
      live = false;
      mic.stop();
      setError(reason);
      setStage("failed");
      setRecord(null);
    };
    const mic = new MicCapture((samples) => {
      if (!live || checking) return;
      lastSample = Date.now();
      for (const frame of session.push(samples)) {
        if (clip) {
          if (warmup > 0) {
            if (--warmup === 0) setStage("recording");
            continue;
          }
          clip.set(frame, pos);
          pos += frame.length;
          setMeter({ progress: pos / clip.length, level: Math.min(1, rms(frame) * 12) });
          if (pos === clip.length) {
            checking = true;
            mic.stop();
            setStage("analyzing");
            ready.postMessage({ type: "record", pcm: clip } satisfies WakeInput, [clip.buffer]);
            break;
          }
        } else {
          if (++pending > 25) { fail("裝置處理速度不足，請關閉其他分頁後重試"); return; }
          ready.postMessage({ type: "listen", pcm: frame } satisfies WakeInput, [frame.buffer]);
        }
      }
    });

    const verify = async (embedding?: number[]) => {
      checking = true;
      setStage("checking");
      const attempt = new AbortController();
      verification = attempt;
      const timer = window.setTimeout(() => attempt.abort(), 5000);
      try {
        const result = await request({ revision, action: { type: "verify", keyword, embedding } }, attempt.signal);
        if (!live) return;
        if (result.matched === true && !attempt.signal.aborted && !document.hidden && send.current({ type: "ui_action", action: "wake" })) {
          mic.stop();
          setNotice("");
          setError("");
          return;
        }
        setNotice(result.matched ? "連線中斷，請再試一次" : "聲紋不符，請再試一次");
      } catch (e) {
        if (!live) return;
        if (e instanceof Stale) void refresh();
        setError(attempt.signal.aborted ? "喚醒逾時，請再說一次" : message(e));
      } finally {
        clearTimeout(timer);
      }
      if (live) {
        checking = false;
        ready.postMessage({ type: "reset" });
        setStage("listening");
      }
    };

    const receive = ({ data }: MessageEvent<WakeOutput>) => {
      if (!live) return;
      if (data.type === "processed") pending = Math.max(0, pending - 1);
      if (data.type === "error") fail(data.message);
      if (data.type === "hit" && !checking && !record) void verify(data.embedding);
      if (data.type === "recorded" && record && checking) {
        const { slot, name } = record;
        void save(revision, { type: "enroll", slot, name, embedding: data.embedding }, "已儲存「" + name + "」的聲紋").finally(cancel);
      }
    };

    ready.onmessage = receive;
    ready.postMessage({ type: "reset" });
    setStage("loading");
    let watchdog: number | undefined;
    const resume = () => mic.resume();
    window.addEventListener("pointerdown", resume);
    void mic.start().then(() => {
      if (!live) { mic.stop(); return; }
      if (!record) setStage("listening");
      lastSample = Date.now();
      watchdog = window.setInterval(() => {
        if (live && !checking && Date.now() - lastSample > 5000) fail("麥克風沒有訊號，請檢查權限再重試");
      }, 2000);
    }).catch((e) => fail(describeMediaError(e, "麥克風")));
    return () => {
      live = false;
      verification?.abort();
      mic.stop();
      clearInterval(watchdog);
      window.removeEventListener("pointerdown", resume);
      ready.onmessage = null;
      ready.postMessage({ type: "reset" });
    };
  }, [ready, running, available, record, keyword, revision, cancel, refresh, save]);

  return { prefs, enabled, toggle, stage, available, busy, error, notice, record, meter, start, cancel, save, restart, refresh };
}
