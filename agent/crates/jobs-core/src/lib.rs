//! Ssun JOBS agent 核心：外掛式執行環境（平台無關）。
//!
//! 設計參考 DeepSeek Harness（dsh）：agent loop、路由器、工具註冊表、對話紀錄都是可替換的外掛，
//! 由 [`runtime::RuntimeBuilder`] 組裝成 [`runtime::Runtime`]；每個裝置一個
//! [`conversation::Conversation`] 負責依協定產生畫面狀態。
//!
//! 本 crate 不含 HTTP 伺服器（axum）與平台專屬相依，方便日後嵌入 Android / iOS（Tauri 2 mobile、uniffi）。

pub mod agent_loop;
pub mod builtin;
pub mod conversation;
pub mod llm;
pub mod media;
pub mod platform;
pub mod providers;
pub mod router;
pub mod runtime;
pub mod session_log;
pub mod skills;
pub mod speech;
pub mod subprocess;
pub mod tools;

pub use agent_loop::{AgentLoop, LoopError, LoopInput, LoopOutcome, ToolCallingLoop, ToolExecutor};
pub use builtin::{SkillReadTool, UiNavigateTool};
pub use conversation::{presentation_for, Conversation, TurnInput};
pub use llm::{ChatMessage, ChatRequest, LlmProvider, ToolCall, ToolSpec};
pub use providers::{MockProvider, OpenAiCompatConfig, OpenAiCompatProvider};
pub use router::{RouteAction, RouteContext, RouteOutcome, Router, RuleRouter};
pub use runtime::{
    BuiltinsPlugin, ConversationConfig, Plugin, Runtime, RuntimeBuilder, SkillsPlugin,
};
pub use session_log::{JsonlSessionLog, LogEntry, NullSessionLog, SessionLog};
pub use skills::{SkillInfo, SkillLoader};
pub use speech::{AudioClip, SpeechProvider, SynthesizedAudio};
pub use subprocess::SubprocessTool;
pub use tools::{Tool, ToolContext, ToolEffect, ToolMeta, ToolOutput, ToolProgress, ToolRegistry};

pub use jobs_protocol as protocol;

/// agent 版本。
pub const AGENT_VERSION: &str = env!("CARGO_PKG_VERSION");
