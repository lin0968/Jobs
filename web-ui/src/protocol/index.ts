// App 程式碼唯一的協定匯入點。
// 目前使用手寫的 ./types（對照 docs/protocol.md）。
// 等 agent 匯出 JSON Schema 並執行 `npm run gen:protocol` 後，可改為：
//   export * from "./generated";
// 並保留 PROTOCOL_VERSION 常數（JSON Schema 不含常數）。
export * from "./types";
export type { AuthRequest, AuthReply, Gender, MemberSettings, WakeSettings, VoiceSlot, WakeRequest, WakeAction, SettingsChange, ServiceAccount, ServiceProvider } from "./generated";
