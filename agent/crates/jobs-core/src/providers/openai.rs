//! OpenAI 相容 API 提供者（model-server、DeepSeek、OpenAI、vLLM…）。

use std::time::Duration;

use async_trait::async_trait;
use serde_json::{json, Value};

use crate::llm::{ChatMessage, ChatRequest, LlmProvider};
use crate::speech::{pcm_to_wav, AudioClip, SpeechProvider, SynthesizedAudio};

/// OpenAI 相容服務設定。
#[derive(Debug, Clone)]
pub struct OpenAiCompatConfig {
    /// 例如 `http://127.0.0.1:8001/v1`、`https://api.deepseek.com/v1`。
    pub base_url: String,
    pub api_key: Option<String>,
    pub model: String,
    pub temperature: Option<f32>,
    pub stt_model: String,
    pub tts_model: String,
    pub voice: String,
    /// STT 語言提示，例如 `zh`。
    pub language: Option<String>,
    /// TTS 音檔格式（`wav` | `mp3` …）。
    pub tts_format: String,
    pub timeout: Duration,
}

impl Default for OpenAiCompatConfig {
    fn default() -> Self {
        Self {
            base_url: "http://127.0.0.1:8001/v1".into(),
            api_key: None,
            model: "default".into(),
            temperature: None,
            stt_model: "whisper-1".into(),
            tts_model: "tts-1".into(),
            voice: "alloy".into(),
            language: Some("zh".into()),
            tts_format: "wav".into(),
            timeout: Duration::from_secs(120),
        }
    }
}

/// OpenAI 相容 API 的 LLM + 語音提供者（reqwest + rustls，不依賴 OpenSSL）。
#[derive(Debug, Clone)]
pub struct OpenAiCompatProvider {
    cfg: OpenAiCompatConfig,
    http: reqwest::Client,
}

impl OpenAiCompatProvider {
    pub fn new(cfg: OpenAiCompatConfig) -> anyhow::Result<Self> {
        let http = reqwest::Client::builder()
            .timeout(cfg.timeout)
            .connect_timeout(Duration::from_secs(10))
            // 比 uvicorn 預設的 keep-alive（5 秒）短，避免重用已被伺服器關閉的連線
            .pool_idle_timeout(Duration::from_secs(4))
            .build()?;
        Ok(Self { cfg, http })
    }

    pub fn config(&self) -> &OpenAiCompatConfig {
        &self.cfg
    }

    fn url(&self, path: &str) -> String {
        format!(
            "{}/{}",
            self.cfg.base_url.trim_end_matches('/'),
            path.trim_start_matches('/')
        )
    }

    fn auth(&self, rb: reqwest::RequestBuilder) -> reqwest::RequestBuilder {
        match &self.cfg.api_key {
            Some(k) if !k.is_empty() => rb.bearer_auth(k),
            _ => rb,
        }
    }

    async fn check(resp: reqwest::Response) -> anyhow::Result<reqwest::Response> {
        let status = resp.status();
        if status.is_success() {
            return Ok(resp);
        }
        let body = resp.text().await.unwrap_or_default();
        let snippet: String = body.chars().take(500).collect();
        anyhow::bail!("HTTP {status}：{snippet}")
    }
}

/// 建立 chat/completions 請求本文。
pub fn chat_body(model: &str, temperature: Option<f32>, request: &ChatRequest) -> Value {
    let mut body = json!({
        "model": model,
        "messages": request.messages,
        "stream": false,
    });
    if !request.tools.is_empty() {
        let tools: Vec<Value> = request
            .tools
            .iter()
            .map(|t| {
                json!({
                    "type": "function",
                    "function": { "name": t.name, "description": t.description, "parameters": t.parameters }
                })
            })
            .collect();
        body["tools"] = Value::Array(tools);
        body["tool_choice"] = json!("auto");
    }
    if let Some(t) = temperature {
        body["temperature"] = json!(t);
    }
    body
}

/// 解析 chat/completions 回應中的第一個 message。
pub fn parse_chat_response(v: &Value) -> anyhow::Result<ChatMessage> {
    let msg = v
        .pointer("/choices/0/message")
        .ok_or_else(|| anyhow::anyhow!("回應缺少 choices[0].message"))?;
    let mut m: ChatMessage = serde_json::from_value(msg.clone())?;
    // 推理模型（Qwen3、DeepSeek-R1…）可能把推理放在 content 的 <think> 裡：不可顯示或朗讀
    m.content = m
        .content
        .map(|c| crate::llm::strip_reasoning(&c))
        .filter(|c| !c.is_empty());
    if m.role.is_empty() {
        m.role = "assistant".into();
    }
    if m.tool_calls.as_ref().is_some_and(|c| c.is_empty()) {
        m.tool_calls = None;
    }
    Ok(m)
}

#[async_trait]
impl LlmProvider for OpenAiCompatProvider {
    fn name(&self) -> &str {
        "openai_compat"
    }

    async fn chat(&self, request: &ChatRequest) -> anyhow::Result<ChatMessage> {
        let body = chat_body(&self.cfg.model, self.cfg.temperature, request);
        let resp = self
            .auth(self.http.post(self.url("chat/completions")))
            .json(&body)
            .send()
            .await?;
        let v: Value = Self::check(resp).await?.json().await?;
        parse_chat_response(&v)
    }

    async fn health(&self) -> bool {
        // 失敗時重試一次（連線池中的連線可能剛好被伺服器關閉）
        for _ in 0..2 {
            let req = self
                .auth(self.http.get(self.url("models")))
                .timeout(Duration::from_secs(5));
            if matches!(req.send().await, Ok(r) if r.status().is_success()) {
                return true;
            }
        }
        false
    }
}

#[async_trait]
impl SpeechProvider for OpenAiCompatProvider {
    fn name(&self) -> &str {
        "openai_compat"
    }

    async fn transcribe(&self, clip: &AudioClip) -> anyhow::Result<String> {
        let wav = pcm_to_wav(&clip.pcm, clip.sample_rate, clip.channels);
        let file = reqwest::multipart::Part::bytes(wav)
            .file_name("audio.wav")
            .mime_str("audio/wav")?;
        let mut form = reqwest::multipart::Form::new()
            .part("file", file)
            .text("model", self.cfg.stt_model.clone())
            .text("response_format", "json");
        if let Some(lang) = &self.cfg.language {
            form = form.text("language", lang.clone());
        }
        let resp = self
            .auth(self.http.post(self.url("audio/transcriptions")))
            .multipart(form)
            .send()
            .await?;
        let v: Value = Self::check(resp).await?.json().await?;
        Ok(v.get("text")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_string())
    }

    async fn synthesize(&self, text: &str) -> anyhow::Result<SynthesizedAudio> {
        let body = json!({
            "model": self.cfg.tts_model,
            "input": text,
            "voice": self.cfg.voice,
            "response_format": self.cfg.tts_format,
        });
        let resp = self
            .auth(self.http.post(self.url("audio/speech")))
            .json(&body)
            .send()
            .await?;
        let resp = Self::check(resp).await?;
        let content_type = resp
            .headers()
            .get(reqwest::header::CONTENT_TYPE)
            .and_then(|v| v.to_str().ok())
            .filter(|s| s.starts_with("audio/"))
            .map(str::to_string)
            .unwrap_or_else(|| match self.cfg.tts_format.as_str() {
                "mp3" => "audio/mpeg".into(),
                "opus" => "audio/ogg".into(),
                "flac" => "audio/flac".into(),
                "aac" => "audio/aac".into(),
                _ => "audio/wav".into(),
            });
        let bytes = resp.bytes().await?.to_vec();
        if bytes.is_empty() {
            anyhow::bail!("TTS 回傳空音檔");
        }
        Ok(SynthesizedAudio {
            bytes,
            content_type,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::llm::{ToolCall, ToolSpec};

    #[test]
    fn body_and_parse() {
        let req = ChatRequest {
            messages: vec![
                ChatMessage::system("s"),
                ChatMessage::assistant_tool_calls(
                    None,
                    vec![ToolCall::new("c1", "x", json!({"a": 1}))],
                ),
                ChatMessage::tool("c1", "ok"),
            ],
            tools: vec![ToolSpec {
                name: "x".into(),
                description: "d".into(),
                parameters: json!({"type": "object"}),
            }],
        };
        let b = chat_body("m", None, &req);
        assert_eq!(b["tools"][0]["type"], "function");
        assert_eq!(
            b["messages"][1]["tool_calls"][0]["function"]["arguments"],
            "{\"a\":1}"
        );
        assert_eq!(b["messages"][2]["tool_call_id"], "c1");

        let resp = json!({"choices": [{"message": {"role": "assistant", "content": null,
            "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "x", "arguments": "{}"}}]}}]});
        let m = parse_chat_response(&resp).unwrap();
        assert!(m.has_tool_calls());
        let resp = json!({"choices": [{"message": {"role": "assistant", "content": "你好", "reasoning_content": "..."}}]});
        assert_eq!(
            parse_chat_response(&resp).unwrap().content.as_deref(),
            Some("你好")
        );
    }
}
