//! 大型語言模型介面（OpenAI chat/completions 風格）。

use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use serde_json::Value;

/// 對話訊息（與 OpenAI 格式相容）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ChatMessage {
    /// `system` | `user` | `assistant` | `tool`
    pub role: String,
    #[serde(default)]
    pub content: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_calls: Option<Vec<ToolCall>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_call_id: Option<String>,
}

impl ChatMessage {
    pub fn system(text: impl Into<String>) -> Self {
        Self::plain("system", text)
    }
    pub fn user(text: impl Into<String>) -> Self {
        Self::plain("user", text)
    }
    pub fn assistant(text: impl Into<String>) -> Self {
        Self::plain("assistant", text)
    }
    /// 工具執行結果。
    pub fn tool(call_id: impl Into<String>, content: impl Into<String>) -> Self {
        Self {
            role: "tool".into(),
            content: Some(content.into()),
            tool_calls: None,
            tool_call_id: Some(call_id.into()),
        }
    }
    /// 帶工具呼叫的 assistant 訊息。
    pub fn assistant_tool_calls(text: Option<String>, calls: Vec<ToolCall>) -> Self {
        Self {
            role: "assistant".into(),
            content: text,
            tool_calls: Some(calls),
            tool_call_id: None,
        }
    }
    fn plain(role: &str, text: impl Into<String>) -> Self {
        Self {
            role: role.into(),
            content: Some(text.into()),
            tool_calls: None,
            tool_call_id: None,
        }
    }
    /// 是否要求呼叫工具。
    pub fn has_tool_calls(&self) -> bool {
        self.tool_calls.as_ref().is_some_and(|c| !c.is_empty())
    }
}

/// 模型要求的工具呼叫。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ToolCall {
    pub id: String,
    #[serde(rename = "type", default = "function_type")]
    pub kind: String,
    pub function: FunctionCall,
}

fn function_type() -> String {
    "function".into()
}

impl ToolCall {
    pub fn new(id: impl Into<String>, name: impl Into<String>, arguments: Value) -> Self {
        Self {
            id: id.into(),
            kind: function_type(),
            function: FunctionCall {
                name: name.into(),
                arguments: arguments.to_string(),
            },
        }
    }
}

/// 工具名稱與參數（`arguments` 為 JSON 字串）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FunctionCall {
    pub name: String,
    #[serde(default)]
    pub arguments: String,
}

/// 提供給模型的工具描述（OpenAI function 格式）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ToolSpec {
    pub name: String,
    pub description: String,
    /// JSON Schema（object）。
    pub parameters: Value,
}

/// 一次對話請求。
#[derive(Debug, Clone, Default)]
pub struct ChatRequest {
    pub messages: Vec<ChatMessage>,
    pub tools: Vec<ToolSpec>,
}

/// LLM 提供者外掛：給定訊息與工具，回傳 assistant 訊息（文字或 tool_calls）。
#[async_trait]
pub trait LlmProvider: Send + Sync {
    /// 外掛名稱（日誌用）。
    fn name(&self) -> &str;
    /// 執行一次 chat completion。
    async fn chat(&self, request: &ChatRequest) -> anyhow::Result<ChatMessage>;
    /// 模型服務是否可用。
    async fn health(&self) -> bool {
        true
    }
}

/// 移除推理模型放在回答裡的 `<think>…</think>`。
///
/// - 完整的區塊整段移除；
/// - 只有結尾 `</think>`（部分模板省略開頭）→ 取最後一個 `</think>` 之後的內容；
/// - 只有開頭 `<think>` 沒有結尾（推理被截斷）→ 從 `<think>` 起全部丟棄。
pub fn strip_reasoning(text: &str) -> String {
    const OPEN: &str = "<think>";
    const CLOSE: &str = "</think>";
    let mut s = text;
    if let Some(i) = s.rfind(CLOSE) {
        if !s[..i].contains(OPEN) {
            s = &s[i + CLOSE.len()..];
        }
    }
    let mut out = String::new();
    let mut rest = s;
    while let Some(i) = rest.find(OPEN) {
        out.push_str(&rest[..i]);
        match rest[i..].find(CLOSE) {
            Some(j) => rest = &rest[i + j + CLOSE.len()..],
            None => {
                rest = "";
                break;
            }
        }
    }
    out.push_str(rest);
    out.trim().to_string()
}

#[cfg(test)]
mod reasoning_tests {
    use super::strip_reasoning;

    #[test]
    fn strips_think_blocks() {
        assert_eq!(
            strip_reasoning("<think>\n用户问…\n</think>\n\n明天會下雨。"),
            "明天會下雨。"
        );
        assert_eq!(strip_reasoning("推理內容</think>好的。"), "好的。");
        assert_eq!(strip_reasoning("好的<think>還沒想完"), "好的");
        assert_eq!(
            strip_reasoning("<think>a</think>甲<think>b</think>乙"),
            "甲乙"
        );
        assert_eq!(strip_reasoning("普通回答"), "普通回答");
        assert_eq!(strip_reasoning("<think>只有推理</think>"), "");
    }
}
