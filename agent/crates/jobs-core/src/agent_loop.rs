//! Agent loop 外掛：LLM ⇄ 工具 的推理迴圈本身也是可替換的外掛。

use std::sync::Arc;

use async_trait::async_trait;
use jobs_protocol::Card;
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
    /// 「宣稱已完成」的字眼。這一輪沒有任何工具成功、模型卻說了這些字時，
    /// 提醒模型一次改用工具；再犯就換成誠實的道歉，避免把沒做的事說成做好了。
    pub claim_markers: Vec<String>,
}

/// 預設的宣稱字眼（繁中，含常見簡體）。
pub const DEFAULT_CLAIM_MARKERS: &[&str] = &[
    "已確認",
    "已设定",
    "已設定",
    "已設好",
    "設定完成",
    "設好了",
    "已開啟",
    "已打開",
    "已關閉",
    "已關掉",
    "已关闭",
    "已取消",
    "已送出",
    "已調整",
    "已調到",
    "已開好",
    "已關好",
    "已開了",
    "已關了",
];

const CLAIM_NUDGE: &str = "（系統提醒）你剛才沒有呼叫任何工具，卻說事情已經完成。這是錯的：沒有呼叫工具就什麼都沒有發生。請現在呼叫對應的工具去做；如果沒有合適的工具或資訊不夠，就照實說做不到或反問使用者。";

const CLAIM_FALLBACK: &str = "抱歉，這件事我剛剛其實沒有做到，可以再說一次嗎？";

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
    fn claims_done(&self, text: &str) -> bool {
        // 「已經關閉了」也算「已關閉」
        let text = text.replace("已經", "已").replace("已经", "已");
        self.claim_markers.iter().any(|m| text.contains(m.as_str()))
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
        let mut nudged = false;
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
                    if !any_success && self.claims_done(text) {
                        if !nudged {
                            nudged = true;
                            tracing::warn!("模型未呼叫工具卻宣稱完成，要求重做：{text}");
                            let nudge = ChatMessage::system(CLAIM_NUDGE);
                            messages.push(nudge.clone());
                            outcome.new_messages.push(nudge);
                            outcome.text = None;
                            continue;
                        }
                        outcome.text = Some(CLAIM_FALLBACK.into());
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
            let mut step_cards = 0usize;
            let mut step_failed = false;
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
                    if out.card.is_some() {
                        step_cards += 1;
                        outcome.card = out.card;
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
            if step_cards > 1 || step_failed {
                // 交給模型統整；最後若只回文字，就不要顯示前面某一張卡
                outcome.card = None;
            }
        }
        Err(LoopError::MaxSteps(self.max_steps))
    }
}
