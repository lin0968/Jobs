//! 內建的模型提供者。

pub mod mock;
pub mod openai;

pub use mock::{MockProvider, MockReply};
pub use openai::{OpenAiCompatConfig, OpenAiCompatProvider};
