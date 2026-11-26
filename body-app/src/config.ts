// 前端時間參數（docs/ui/body-ui-spec.md §6）。
// follow_up / confirming 的逾時由 core 決定，這裡只放前端自己負責的計時。
export const TIMING = {
  /** UI-13 浮動條：成功／資訊類自動收起 */
  compactAutoCollapseMs: 4000,
  /** 主畫面無操作回待機 */
  homeIdleToStandbyMs: 60_000,
  /** 斷線超過此時間才顯示離線，避免閃爍 */
  offlineGraceMs: 3000,
} as const;
