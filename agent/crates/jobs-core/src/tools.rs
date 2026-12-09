//! 工具介面與工具註冊表。

use std::collections::BTreeMap;
use std::sync::Arc;

use async_trait::async_trait;
use jobs_protocol::{Base, Card};
use serde_json::Value;
use tokio::sync::mpsc;
use tokio_util::sync::CancellationToken;

use crate::llm::ToolSpec;

/// 工具的執行屬性（對應 skills/SPEC.md §3）。
#[derive(Debug, Clone, Default, PartialEq)]
pub struct ToolMeta {
    /// 執行前先顯示確認卡（UI-09）。
    pub confirm: bool,
    /// 確認卡問題，`{x}` 以參數代入。
    pub confirm_template: Option<String>,
    /// 長時間工作：顯示 working 卡並接受進度事件。
    pub long_running: bool,
    /// 所屬技能（內建工具為 None）。
    pub skill: Option<String>,
}

/// 工具執行中的進度回報。
#[derive(Debug, Clone, PartialEq)]
pub struct ToolProgress {
    /// 0–1；None 表示不確定進度。
    pub progress: Option<f32>,
    pub step: Option<String>,
}

/// 工具對 UI 的副作用（由 Conversation 套用，工具本身不碰畫面）。
#[derive(Debug, Clone, PartialEq)]
pub enum ToolEffect {
    /// 切換底層畫面。
    Navigate(Base),
}

/// 工具執行結果。
#[derive(Debug, Clone, Default, PartialEq)]
pub struct ToolOutput {
    pub ok: bool,
    /// 給模型看的內容。
    pub content: String,
    /// 直接顯示在畫面上的卡片（不經模型改寫）。
    pub card: Option<Card>,
    /// 失敗原因。
    pub error: Option<String>,
    pub retryable: bool,
    /// 使用者取消（拒絕確認、按取消、斷線、確認逾時）。
    pub cancelled: bool,
    pub effects: Vec<ToolEffect>,
}

impl ToolOutput {
    pub fn success(content: impl Into<String>) -> Self {
        Self {
            ok: true,
            content: content.into(),
            ..Default::default()
        }
    }
    pub fn failure(error: impl Into<String>, retryable: bool) -> Self {
        Self {
            ok: false,
            error: Some(error.into()),
            retryable,
            ..Default::default()
        }
    }
    pub fn cancelled() -> Self {
        Self {
            ok: false,
            error: Some("使用者已取消".into()),
            cancelled: true,
            ..Default::default()
        }
    }
    pub fn with_card(mut self, card: Card) -> Self {
        self.card = Some(card);
        self
    }
    pub fn with_effect(mut self, effect: ToolEffect) -> Self {
        self.effects.push(effect);
        self
    }
    /// 回饋給模型的文字。
    pub fn model_content(&self) -> String {
        if self.ok {
            self.content.clone()
        } else {
            format!("錯誤：{}", self.error.as_deref().unwrap_or("未知錯誤"))
        }
    }
}

/// 呼叫工具時的執行環境。
#[derive(Debug, Clone)]
pub struct ToolContext {
    pub cancel: CancellationToken,
    pub progress: Option<mpsc::UnboundedSender<ToolProgress>>,
    pub device_id: String,
    pub locale: String,
}

impl ToolContext {
    pub fn new(device_id: impl Into<String>) -> Self {
        Self {
            cancel: CancellationToken::new(),
            progress: None,
            device_id: device_id.into(),
            locale: "zh-TW".into(),
        }
    }
    /// 回報進度（沒有接收端時忽略）。
    pub fn report(&self, progress: ToolProgress) {
        if let Some(tx) = &self.progress {
            let _ = tx.send(progress);
        }
    }
}

/// 工具外掛。
#[async_trait]
pub trait Tool: Send + Sync {
    /// 提供給模型的描述。
    fn spec(&self) -> &ToolSpec;
    /// 執行屬性。
    fn meta(&self) -> ToolMeta {
        ToolMeta::default()
    }
    /// 執行工具。失敗請回傳 `ToolOutput::failure`，不要 panic。
    async fn call(&self, args: Value, ctx: ToolContext) -> ToolOutput;
}

/// 工具註冊表（名稱 → 工具）。
#[derive(Clone, Default)]
pub struct ToolRegistry {
    tools: BTreeMap<String, Arc<dyn Tool>>,
}

impl ToolRegistry {
    pub fn new() -> Self {
        Self::default()
    }
    /// 註冊工具；名稱重複時以後者覆蓋並回傳 true。
    pub fn register(&mut self, tool: Arc<dyn Tool>) -> bool {
        let name = tool.spec().name.clone();
        let replaced = self.tools.insert(name.clone(), tool).is_some();
        if replaced {
            tracing::warn!(tool = %name, "工具名稱重複，以後註冊者覆蓋");
        }
        replaced
    }
    pub fn get(&self, name: &str) -> Option<Arc<dyn Tool>> {
        self.tools.get(name).cloned()
    }
    pub fn specs(&self) -> Vec<ToolSpec> {
        self.tools.values().map(|t| t.spec().clone()).collect()
    }
    pub fn names(&self) -> Vec<String> {
        self.tools.keys().cloned().collect()
    }
    pub fn len(&self) -> usize {
        self.tools.len()
    }
    pub fn is_empty(&self) -> bool {
        self.tools.is_empty()
    }
    pub fn iter(&self) -> impl Iterator<Item = (&String, &Arc<dyn Tool>)> {
        self.tools.iter()
    }
}

/// 以 `{key}` 代入參數產生文字（確認卡問題用）。
pub fn fill_template(template: &str, args: &Value) -> String {
    let mut out = template.to_string();
    if let Value::Object(map) = args {
        for (k, v) in map {
            let s = match v {
                Value::String(s) => s.clone(),
                other => other.to_string(),
            };
            out = out.replace(&format!("{{{k}}}"), &s);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn template() {
        assert_eq!(
            fill_template(
                "確定要{action}{room}的{device}嗎？",
                &json!({"action": "關閉", "room": "客廳", "device": "冷氣"})
            ),
            "確定要關閉客廳的冷氣嗎？"
        );
        assert_eq!(
            fill_template("設定 {t} 度", &json!({"t": 26})),
            "設定 26 度"
        );
    }
}
