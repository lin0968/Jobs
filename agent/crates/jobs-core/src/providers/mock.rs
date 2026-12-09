//! 測試用的假模型（LLM + 語音），不需要網路。

use std::collections::VecDeque;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::Mutex;
use std::time::Duration;

use async_trait::async_trait;
use serde_json::Value;

use crate::llm::{ChatMessage, ChatRequest, LlmProvider, ToolCall};
use crate::speech::{pcm_to_wav, AudioClip, SpeechProvider, SynthesizedAudio};

/// 預先排好的回覆。
#[derive(Debug, Clone)]
pub enum MockReply {
    Message(ChatMessage),
    Error(String),
}

/// 假模型：依序回傳排好的回覆；用完後回聲「你說：…」。
#[derive(Debug, Default)]
pub struct MockProvider {
    replies: Mutex<VecDeque<MockReply>>,
    requests: Mutex<Vec<ChatRequest>>,
    transcript: Mutex<String>,
    tts_fail: AtomicBool,
    offline: AtomicBool,
    delay_ms: AtomicUsize,
    call_counter: AtomicUsize,
}

impl MockProvider {
    pub fn new() -> Self {
        Self::default()
    }

    /// 排入一則文字回覆。
    pub fn push_text(&self, text: impl Into<String>) -> &Self {
        self.push(MockReply::Message(ChatMessage::assistant(text)))
    }

    /// 排入一則工具呼叫。
    pub fn push_tool_call(&self, name: &str, args: Value) -> &Self {
        let n = self.call_counter.fetch_add(1, Ordering::SeqCst);
        let call = ToolCall::new(format!("call_{n}"), name, args);
        self.push(MockReply::Message(ChatMessage::assistant_tool_calls(
            None,
            vec![call],
        )))
    }

    /// 排入一次失敗。
    pub fn push_error(&self, message: impl Into<String>) -> &Self {
        self.push(MockReply::Error(message.into()))
    }

    pub fn push(&self, reply: MockReply) -> &Self {
        self.replies.lock().unwrap().push_back(reply);
        self
    }

    /// 設定語音辨識結果。
    pub fn set_transcript(&self, text: impl Into<String>) {
        *self.transcript.lock().unwrap() = text.into();
    }

    pub fn set_tts_fail(&self, fail: bool) {
        self.tts_fail.store(fail, Ordering::SeqCst);
    }

    pub fn set_offline(&self, offline: bool) {
        self.offline.store(offline, Ordering::SeqCst);
    }

    /// 每次 chat 的模擬延遲。
    pub fn set_delay(&self, delay: Duration) {
        self.delay_ms
            .store(delay.as_millis() as usize, Ordering::SeqCst);
    }

    /// 收到過的請求。
    pub fn requests(&self) -> Vec<ChatRequest> {
        self.requests.lock().unwrap().clone()
    }
}

#[async_trait]
impl LlmProvider for MockProvider {
    fn name(&self) -> &str {
        "mock"
    }

    async fn chat(&self, request: &ChatRequest) -> anyhow::Result<ChatMessage> {
        self.requests.lock().unwrap().push(request.clone());
        let delay = self.delay_ms.load(Ordering::SeqCst);
        if delay > 0 {
            tokio::time::sleep(Duration::from_millis(delay as u64)).await;
        }
        let next = self.replies.lock().unwrap().pop_front();
        match next {
            Some(MockReply::Message(m)) => Ok(m),
            Some(MockReply::Error(e)) => Err(anyhow::anyhow!(e)),
            None => {
                let last_user = request
                    .messages
                    .iter()
                    .rev()
                    .find(|m| m.role == "user")
                    .and_then(|m| m.content.clone())
                    .unwrap_or_default();
                Ok(ChatMessage::assistant(format!("你說：{last_user}")))
            }
        }
    }

    async fn health(&self) -> bool {
        !self.offline.load(Ordering::SeqCst)
    }
}

#[async_trait]
impl SpeechProvider for MockProvider {
    fn name(&self) -> &str {
        "mock"
    }

    async fn transcribe(&self, _clip: &AudioClip) -> anyhow::Result<String> {
        Ok(self.transcript.lock().unwrap().clone())
    }

    async fn synthesize(&self, _text: &str) -> anyhow::Result<SynthesizedAudio> {
        if self.tts_fail.load(Ordering::SeqCst) {
            anyhow::bail!("mock TTS 失敗");
        }
        Ok(SynthesizedAudio {
            bytes: pcm_to_wav(&[0u8; 3200], 16000, 1),
            content_type: "audio/wav".into(),
        })
    }
}
