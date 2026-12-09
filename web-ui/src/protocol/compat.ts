// 編譯期檢查：手寫的 types.ts 與 agent 匯出 schema 產生的 generated.ts 互相相容。
// 任一方向不相容時 `npm run typecheck` 會失敗，提醒同步 docs/protocol.md 與 types.ts。
// （generated.ts 由 `npm run gen:protocol` 產生；本檔不在執行期使用）
import type * as G from "./generated";
import type * as H from "./types";

type Assert<T extends true> = T;
type Mutual<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false;
type Extends<A, B> = [A] extends [B] ? true : false;

// agent 送來的訊息：generated 必須能被手寫型別接受（app_id 在 Rust 端是 string，手寫版收斂為 AppId，故只檢查卡片等）
export type _Card = Assert<Mutual<G.Card, H.Card>>;
export type _Phase = Assert<Mutual<G.Phase, H.Phase>>;
export type _Presentation = Assert<Mutual<G.Presentation, H.Presentation>>;
export type _UiAction = Assert<Mutual<G.UiAction, H.UiAction>>;
export type _Role = Assert<Mutual<G.Role, H.Role>>;
export type _Status = Assert<Mutual<G.Status, H.Status>>;
// web-ui 送出的訊息必須是 agent 接受的格式
export type _Client = Assert<Extends<H.ClientMessage, G.ClientMessage>>;
// 手寫的快照（AppId 較窄）必須是 agent 快照的子集
export type _Snapshot = Assert<Extends<H.UiSnapshot, G.UiSnapshot>>;
export type _Server = Assert<Extends<Exclude<H.AgentMessage, H.WelcomeMessage | H.UiMessage>, G.ServerMessage>>;
