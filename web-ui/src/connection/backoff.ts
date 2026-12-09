// 重連退避：指數成長＋隨機抖動，上限 maxMs。純函式，方便測試。

export interface BackoffOptions {
  /** 第一次重試的基準延遲（ms） */
  baseMs: number;
  /** 上限（ms） */
  maxMs: number;
  /** 每次乘上的倍率 */
  factor: number;
  /** 抖動比例 0–1；0.2 表示 ±20% */
  jitter: number;
}

export const DEFAULT_BACKOFF: BackoffOptions = { baseMs: 500, maxMs: 15_000, factor: 2, jitter: 0.2 };

/**
 * 第 attempt 次（從 0 起算）重連前要等待的毫秒數。
 * @param random 回傳 [0, 1) 的亂數來源（測試時可注入固定值）
 */
export function backoffDelay(attempt: number, opts: BackoffOptions = DEFAULT_BACKOFF, random: () => number = Math.random): number {
  const n = Math.max(0, Math.floor(attempt));
  const raw = Math.min(opts.maxMs, opts.baseMs * Math.pow(opts.factor, n));
  const spread = raw * opts.jitter;
  const jittered = raw - spread + random() * spread * 2;
  return Math.round(Math.min(opts.maxMs, Math.max(0, jittered)));
}
