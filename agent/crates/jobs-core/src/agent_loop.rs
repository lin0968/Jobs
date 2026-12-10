//! Agent loop 外掛：LLM ⇄ 工具 的推理迴圈本身也是可替換的外掛。

use std::sync::Arc;

use async_trait::async_trait;
use jobs_protocol::{Card, InfoItem};
use tokio_util::sync::CancellationToken;

use crate::llm::{ChatMessage, ChatRequest, LlmProvider, ToolCall, ToolSpec};
use crate::tools::ToolOutput;

/// 執行工具呼叫的介面（由 Conversation 提供：處理確認卡、working 卡、取消等 UI 流程）。
#[async_trait]
pub trait ToolExecutor: Send + Sync {
    async fn execute(&self, call: &ToolCall) -> ToolOutput;
}

/// 一次 loop 的輸入。
pub struct LoopInput {
    /// 系統提示 + 歷史 + 本輪使用者訊息。
    pub messages: Vec<ChatMessage>,
    pub tools: Vec<ToolSpec>,
    pub llm: Arc<dyn LlmProvider>,
    pub executor: Arc<dyn ToolExecutor>,
    pub cancel: CancellationToken,
}

/// 工具失敗資訊。
#[derive(Debug, Clone, PartialEq)]
pub struct ToolFailure {
    pub tool: String,
    pub error: String,
    pub retryable: bool,
}

/// 一次 loop 的結果。
#[derive(Debug, Clone, Default)]
pub struct LoopOutcome {
    /// 模型最後說的話。
    pub text: Option<String>,
    /// 工具回傳的卡片（最後一張），原樣顯示。
    pub card: Option<Card>,
    /// 最後一次工具呼叫失敗（之後沒有成功的工具呼叫）。
    pub last_failure: Option<ToolFailure>,
    /// 本輪新增的訊息（assistant / tool）。
    pub new_messages: Vec<ChatMessage>,
    /// 實際的 LLM 呼叫次數。
    pub steps: usize,
    /// 本輪成功完成的操作（設備卡、完成卡的口語文字），讓對話記得「剛剛做了什麼」。
    pub actions: Vec<String>,
}

/// 使用者在問過去做過的事（「剛剛改了哪些」）：模型依記憶回答「已關閉客廳燈」是正確的，不算沒做卻宣稱完成。
const PAST_MARKERS: &[&str] = &[
    "剛剛",
    "剛才",
    "了沒",
    "好了嗎",
    "做了哪些",
    "改了哪些",
    "開關了哪些",
    "做過",
    "總結",
    "哪些變更",
    "幫我改了",
];

/// 回答裡的每個數字是否都已出現在這一句之前的對話（系統說明、先前的回答與工具結果）。
fn numbers_seen_before(text: &str, messages: &[ChatMessage]) -> bool {
    let last_user = messages.iter().rposition(|m| m.role == "user");
    let context: String = messages
        .iter()
        .enumerate()
        .filter(|(i, m)| Some(*i) != last_user && m.role != "user")
        .filter_map(|(_, m)| m.content.as_deref())
        .collect::<Vec<_>>()
        .join("\n");
    let mut nums = text
        .split(|c: char| !c.is_ascii_digit())
        .filter(|s| !s.is_empty())
        .peekable();
    nums.peek().is_some() && nums.all(|n| context.contains(n))
}

fn asks_about_past(messages: &[ChatMessage]) -> bool {
    messages
        .iter()
        .rev()
        .find(|m| m.role == "user")
        .and_then(|m| m.content.as_deref())
        .is_some_and(|t| PAST_MARKERS.iter().any(|k| t.contains(k)))
}

/// loop 失敗。
#[derive(Debug, Clone, PartialEq, thiserror::Error)]
pub enum LoopError {
    #[error("已取消")]
    Cancelled,
    #[error("模型呼叫失敗：{0}")]
    Llm(String),
    #[error("超過最大推理步數（{0}）")]
    MaxSteps(usize),
}

/// Agent loop 外掛。
#[async_trait]
pub trait AgentLoop: Send + Sync {
    fn name(&self) -> &str;
    async fn run(&self, input: LoopInput) -> Result<LoopOutcome, LoopError>;
}

/// 預設 loop：呼叫 LLM → 執行 tool_calls → 把結果回饋給 LLM，直到模型只回文字或達到步數上限。
#[derive(Debug, Clone)]
pub struct ToolCallingLoop {
    pub max_steps: usize,
    /// 工具回傳卡片後就結束（卡片本身就是回答，省一次 LLM 呼叫）。
    /// 只在「這一步只有一個工具出卡片、而且沒有工具失敗」時才提早結束；
    /// 一句話做好幾件事或有部分失敗時，交回模型統整，避免只顯示其中一張卡而把失敗吞掉。
    pub stop_on_card: bool,
    /// 「宣稱已完成」的字眼：出現「已」＋這些動詞（例如「已調至」「已經關閉」），或下方的完成片語。
    /// 這一輪沒有任何工具成功、模型卻這樣說時，提醒模型一次改用工具；再犯就換成誠實的道歉，
    /// 避免把沒做的事說成做好了。
    pub claim_markers: Vec<String>,
}

/// 預設：接在「已」後面代表完成的動詞（繁中，含常見簡體）。
pub const DEFAULT_CLAIM_MARKERS: &[&str] = &[
    "調", "调", "設", "设", "開", "开", "關", "关", "打開", "取消", "送出", "確認", "确认", "切換",
    "完成", "啟動", "啟用", "停止", "刪除", "新增", "記下", "幫你", "幫您", "為你", "為您", "替你",
    "替您", "把", "從", "刪", "删",
];

/// 不靠「已」也代表完成的片語。
const CLAIM_PHRASES: &[&str] = &[
    "設定完成",
    "設好了",
    "調好了",
    "開好了",
    "關好了",
    "幫你設定",
    "幫您設定",
    "為您設定",
    "調高至",
    "調低至",
    // 說「正在做／稍等」卻沒有呼叫工具：之後不會有下文
    "稍等",
    "正在檢查",
    "正在查",
    "正在幫",
    "正在為",
];

/// 完全沒有呼叫工具卻講出量測數字（溫度、百分比）：多半是編的。
/// 工具失敗後說明範圍（「只能設定在 16–30°C」）是正常的，所以只在沒呼叫過工具時檢查。
const FACT_MARKERS: &[&str] = &["°C", "%", "降雨機率"];

const CLAIM_NUDGE: &str = "（系統提醒）你剛才沒有成功呼叫任何工具，卻說事情已經做了、正在做，或講出了沒查過的數字。這是錯的：沒有呼叫工具就什麼都沒有發生，也沒有任何資料。請現在呼叫對應的工具去做或去查；如果工具失敗、沒有合適的工具或資訊不夠，就照實說做不到或反問使用者。";

// 打字的人也會看到這句，不要用「聽」；說清楚沒有變更，請他換個說法
// 「換個說法」對長輩太抽象：直接給一句可以照著說的例子
const CLAIM_FALLBACK: &str =
    "抱歉，這次沒有處理好，也沒有執行任何動作。可以把整句再說一次嗎？例如「客廳的燈打開」。";

impl Default for ToolCallingLoop {
    fn default() -> Self {
        Self {
            max_steps: 8,
            stop_on_card: true,
            claim_markers: DEFAULT_CLAIM_MARKERS
                .iter()
                .map(|s| s.to_string())
                .collect(),
        }
    }
}

impl ToolCallingLoop {
    fn claims_done(&self, text: &str, check_facts: bool) -> bool {
        // 「已經關閉了」也算「已關閉」；問句（以「？」結尾的子句）不算宣稱。
        // 以逗號切成子句：「已經關掉客廳的燈了，您要開哪個房間的燈呢？」前半仍是宣稱
        // 「已經都刪掉囉」「已全部關好」：中間的「都／全部」不影響宣稱
        let text = text
            .replace("已經", "已")
            .replace("已经", "已")
            .replace("已都", "已")
            .replace("已全部", "已");
        let text: String = text
            .split_inclusive(['。', '！', '!', '；', '\n', '？', '?', '，', ','])
            .filter(|s| !s.trim_end().ends_with(['？', '?']))
            .collect();
        if check_facts && FACT_MARKERS.iter().any(|p| text.contains(p)) {
            return true;
        }
        if CLAIM_PHRASES.iter().any(|p| text.contains(p)) {
            return true;
        }
        text.match_indices('已').any(|(i, _)| {
            let rest = &text[i + '已'.len_utf8()..];
            self.claim_markers
                .iter()
                .any(|m| rest.starts_with(m.as_str()))
        })
    }
}

#[async_trait]
impl AgentLoop for ToolCallingLoop {
    fn name(&self) -> &str {
        "tool_calling_loop"
    }

    async fn run(&self, input: LoopInput) -> Result<LoopOutcome, LoopError> {
        let LoopInput {
            mut messages,
            tools,
            llm,
            executor,
            cancel,
        } = input;
        let mut outcome = LoopOutcome::default();
        let mut any_success = false;
        let mut any_call = false;
        let mut nudged = false;
        let past = asks_about_past(&messages);
        for _ in 0..self.max_steps {
            if cancel.is_cancelled() {
                return Err(LoopError::Cancelled);
            }
            let request = ChatRequest {
                messages: messages.clone(),
                tools: tools.clone(),
            };
            let reply = tokio::select! {
                r = llm.chat(&request) => r.map_err(|e| LoopError::Llm(format!("{e:#}")))?,
                _ = cancel.cancelled() => return Err(LoopError::Cancelled),
            };
            outcome.steps += 1;
            messages.push(reply.clone());
            outcome.new_messages.push(reply.clone());
            let calls = reply.tool_calls.clone().unwrap_or_default();
            if calls.is_empty() {
                outcome.text = reply.content.filter(|t| !t.trim().is_empty());
                if let Some(text) = &outcome.text {
                    // 數字都在先前的對話裡出現過（例如解釋剛剛卡片上的「40%」）就不算編造
                    let facts = !any_call && !numbers_seen_before(text, &messages);
                    if !any_success && !past && self.claims_done(text, facts) {
                        if !nudged {
                            nudged = true;
                            tracing::warn!("模型未呼叫工具卻宣稱完成，要求重做：{text}");
                            // 把錯的回覆拿掉再重做：留著的話小模型會照抄自己剛剛那句
                            messages.pop();
                            outcome.new_messages.pop();
                            let nudge = ChatMessage::system(CLAIM_NUDGE);
                            messages.push(nudge.clone());
                            outcome.new_messages.push(nudge);
                            outcome.text = None;
                            continue;
                        }
                        outcome.text = Some(CLAIM_FALLBACK.into());
                    }
                }
                if let Some(text) = outcome.text.as_mut() {
                    // 一句話多件事、有成功也有失敗時，模型常只講失敗的那件（「鬧鐘時間過了」），
                    // 使用者就以為全部沒做；模型沒提到的成功結果補在前面
                    let missing: Vec<&str> = outcome
                        .actions
                        .iter()
                        .map(String::as_str)
                        .filter(|a| {
                            // 「客廳冷氣已開啟…」的主詞（「已」之前）沒出現在模型的話裡，才算沒提到
                            let subject = a.split('已').next().unwrap_or(a);
                            !subject.is_empty() && !text.contains(subject)
                        })
                        .collect();
                    if !missing.is_empty() && outcome.last_failure.is_some() {
                        let done: String = missing
                            .iter()
                            .map(|a| format!("{}。", a.trim_end_matches('。')))
                            .collect();
                        *text = format!("{done}{text}");
                    }
                }
                if outcome.text.is_some() {
                    // 有成功也有失敗時，模型的文字已經交代了全部結果；
                    // 不能重試的失敗（多半是要使用者說清楚）也交給模型的話來反問，不顯示「任務失敗」
                    let keep_error = outcome.last_failure.as_ref().is_some_and(|f| f.retryable);
                    if any_success || !keep_error {
                        outcome.last_failure = None;
                    }
                }
                return Ok(outcome);
            }
            any_call = true;
            let mut step_cards = 0usize;
            let mut step_failed = false;
            // 每張卡的文字都來自工具讀回的實際狀態；多件事都成功時直接用它們回答，
            // 不讓模型自己重寫數字（曾發生「調暗至 50%」但實際是 60%）
            let mut step_speech: Vec<String> = Vec::new();
            // 多件事的結果一件一列（清單卡），比一大段文字容易看出哪件做了什麼
            let mut step_items: Vec<InfoItem> = Vec::new();
            // 天氣、資訊卡是資料，使用者常在比較（「哪裡比較熱」）：要交回模型先講結論，不直接串起來念
            let mut step_only_actions = true;
            for call in &calls {
                if cancel.is_cancelled() {
                    return Err(LoopError::Cancelled);
                }
                let out = executor.execute(call).await;
                if out.cancelled {
                    return Err(LoopError::Cancelled);
                }
                let msg = ChatMessage::tool(&call.id, out.model_content());
                messages.push(msg.clone());
                outcome.new_messages.push(msg);
                if out.ok {
                    any_success = true;
                    outcome.last_failure = None;
                    if let Some(card) = out.card {
                        if !matches!(
                            card,
                            Card::Device { .. } | Card::QuickDone { .. } | Card::Speech { .. }
                        ) {
                            step_only_actions = false;
                        }
                        if matches!(card, Card::Device { .. } | Card::QuickDone { .. }) {
                            outcome.actions.push(card.speech_text());
                        }
                        step_cards += 1;
                        step_speech.push(card.speech_text());
                        match &card {
                            Card::Device {
                                room,
                                device,
                                value,
                                unit,
                                confirmed,
                                ..
                            } => step_items.push(InfoItem {
                                label: format!("{room}{device}"),
                                value: format!(
                                    "{value}{}{}",
                                    unit.as_deref().unwrap_or(""),
                                    if *confirmed { "" } else { "（未確認）" }
                                ),
                            }),
                            // 兩個鬧鐘都寫「鬧鐘已設定 09:00」分不出來：附上卡片的說明（「明天早上・倒垃圾」）
                            Card::QuickDone {
                                title,
                                value,
                                caption,
                                ..
                            } => step_items.push(InfoItem {
                                label: title.clone(),
                                value: match caption.as_deref().filter(|c| !c.is_empty()) {
                                    Some(c) => format!("{value}（{c}）"),
                                    None => value.clone(),
                                },
                            }),
                            _ => {}
                        }
                        outcome.card = Some(card);
                    }
                } else {
                    step_failed = true;
                    outcome.last_failure = Some(ToolFailure {
                        tool: call.function.name.clone(),
                        error: out.error.unwrap_or_default(),
                        retryable: out.retryable,
                    });
                }
            }
            if self.stop_on_card && outcome.card.is_some() && step_cards == 1 && !step_failed {
                return Ok(outcome);
            }
            if step_cards > 1 && !step_failed && step_cards == calls.len() && step_only_actions {
                let text = step_speech
                    .iter()
                    .map(|s| s.trim().trim_end_matches(['。', '.']).to_string())
                    .filter(|s| !s.is_empty())
                    .collect::<Vec<_>>()
                    .join("；");
                outcome.card = Some(if step_items.len() == step_cards {
                    Card::Info {
                        title: format!("完成 {step_cards} 件事"),
                        body: String::new(),
                        items: Some(step_items),
                        // 細節已經一件一列在卡片上，下面的回答只講一句，不要重複一大段
                        summary: Some(format!("好，{step_cards} 件事都做好了。")),
                    }
                } else {
                    Card::Speech {
                        text: format!("{text}。"),
                    }
                });
                outcome.last_failure = None;
                return Ok(outcome);
            }
            if step_cards > 1 || step_failed {
                // 交給模型統整；最後若只回文字，就不要顯示前面某一張卡
                outcome.card = None;
            }
        }
        Err(LoopError::MaxSteps(self.max_steps))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn numbers_from_earlier_turns_are_not_made_up() {
        // 解釋剛剛卡片上的「40%」不算編造；沒出現過的數字仍要擋
        let msgs = vec![
            ChatMessage::system("你已經完成的操作：08:30 客廳燈已開啟，亮度 40%。"),
            ChatMessage::user("四十是什麼意思"),
        ];
        assert!(numbers_seen_before("40 是亮度 40%。", &msgs));
        assert!(!numbers_seen_before("台北今天 25°C。", &msgs));
        assert!(!numbers_seen_before("沒有數字。", &msgs));
    }

    #[test]
    fn detects_completion_claims() {
        let l = ToolCallingLoop::default();
        for t in [
            "卧室燈光已調至 30% 亮度。",
            "已經關掉客廳的燈了，您要開哪個房間的燈呢？",
            "客廳電視音量已調至 100%",
            "好，已經關閉了。",
            "設備已確認：臥室燈 現在 關閉。",
            "鬧鐘設好了",
            "客廳冷氣已從 27°C 調高至 29°C，冷房模式。",
            "正在檢查臥室的除濕機狀態…（稍等）",
            "台北後天溫度 22°C，有 80% 降雨機率",
        ] {
            assert!(l.claims_done(t, true), "{t}");
        }
        for t in [
            "您要調到多少亮度呢？",
            "目前還無法幫忙叫計程車。",
            "我是 Ssun JOBS，有什麼可以幫忙的嗎？",
            "要哪個房間的燈呢？",
            "要調到 26°C 嗎？",
            "9歲小孩建議晚上8到9點睡比較好。",
        ] {
            assert!(!l.claims_done(t, true), "{t}");
        }
        assert!(l.claims_done("目前沒有任何標籤為「吃藥」的鬧鐘了，已經都刪掉囉！", false));
        // 工具失敗後說明範圍：不算編造
        assert!(!l.claims_done("冷氣只能設定在 16–30°C 之間。", false));
    }
}
