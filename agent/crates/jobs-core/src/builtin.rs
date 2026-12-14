//! 內建工具：`ui_navigate`、`skill_read`。

use std::collections::BTreeMap;

use async_trait::async_trait;
use jobs_protocol::{app_ids, Base, Card};
use serde_json::{json, Value};

use crate::llm::ToolSpec;
use crate::tools::{Tool, ToolContext, ToolEffect, ToolOutput};

/// `ui_navigate`：切換畫面（待機、主畫面、某個 app）。
pub struct UiNavigateTool {
    spec: ToolSpec,
}

impl Default for UiNavigateTool {
    fn default() -> Self {
        Self::new()
    }
}

impl UiNavigateTool {
    pub const NAME: &'static str = "ui_navigate";

    pub fn new() -> Self {
        Self {
            spec: ToolSpec {
                name: Self::NAME.into(),
                description: "切換螢幕畫面：standby 時鐘畫面（待機；使用者說「回去」「回到時鐘／看時間的畫面」時用這個）、home 主畫面（四個功能方塊）、app 開啟應用程式（需 app_id：camera 雲監視器、drive 雲端硬碟、docs 文書處理、home_butler 智慧管家、settings 個人設定）".into(),
                parameters: json!({
                    "type": "object",
                    "properties": {
                        "target": { "type": "string", "enum": ["standby", "home", "app"], "description": "目標畫面" },
                        "app_id": { "type": "string", "enum": app_ids::ALL, "description": "target=app 時必填" }
                    },
                    "required": ["target"]
                }),
            },
        }
    }
}

pub(crate) fn app_label(id: &str) -> &str {
    match id {
        app_ids::CAMERA => "雲監視器",
        app_ids::DRIVE => "雲端硬碟",
        app_ids::DOCS => "文書處理",
        app_ids::HOME_BUTLER => "智慧管家",
        app_ids::SETTINGS => "設定",
        other => other,
    }
}

#[async_trait]
impl Tool for UiNavigateTool {
    fn spec(&self) -> &ToolSpec {
        &self.spec
    }
    async fn call(&self, args: Value, _ctx: ToolContext) -> ToolOutput {
        let target = args.get("target").and_then(Value::as_str).unwrap_or("");
        let (base, label) = match target {
            "standby" => (Base::Standby, "時鐘畫面".to_string()),
            "home" => (Base::Home, "主畫面".to_string()),
            "app" => {
                let Some(id) = args.get("app_id").and_then(Value::as_str) else {
                    return ToolOutput::failure("target=app 時必須提供 app_id", false);
                };
                if !app_ids::ALL.contains(&id) {
                    return ToolOutput::failure(format!("未知的 app_id：{id}"), false);
                }
                (Base::App { app_id: id.into() }, app_label(id).to_string())
            }
            other => return ToolOutput::failure(format!("未知的 target：{other}"), false),
        };
        // 換頁的結果直接用固定的話說：模型曾在切到主畫面後說「已切換回雲監視器」
        let speech = match &base {
            Base::Standby => "好，回到時鐘畫面了。".to_string(),
            Base::Home => "好，這是主畫面，點方塊可以打開功能。".to_string(),
            Base::App { app_id } if app_id == "camera" => {
                "好，打開雲監視器了，畫面要等監視器連上才會出現。".to_string()
            }
            Base::App { .. } => format!("好，打開{label}了。"),
        };
        let mut msg = format!("已切換到{label}");
        if matches!(&base, Base::App { app_id } if app_id == "camera") {
            // 模型看不到監視器是否連上，也不能分析畫面；不可以說「現在可以看到即時畫面了」
            msg.push_str("。畫面要等監視器連上才會出現，你無法得知是否已連上，也看不到畫面內容；只說已切換，請使用者看螢幕");
        }
        ToolOutput::success(msg)
            .with_card(Card::Speech { text: speech })
            .with_effect(ToolEffect::Navigate(base))
    }
}

/// `skill_read`：讀取技能的完整說明（漸進揭露）。
pub struct SkillReadTool {
    spec: ToolSpec,
    bodies: BTreeMap<String, String>,
}

impl SkillReadTool {
    pub const NAME: &'static str = "skill_read";

    pub fn new(bodies: BTreeMap<String, String>) -> Self {
        let names: Vec<&String> = bodies.keys().collect();
        Self {
            spec: ToolSpec {
                name: Self::NAME.into(),
                description: "讀取某個技能的完整使用說明（SKILL.md）。使用技能前先呼叫。".into(),
                parameters: json!({
                    "type": "object",
                    "properties": {
                        "name": { "type": "string", "enum": names, "description": "技能名稱" }
                    },
                    "required": ["name"]
                }),
            },
            bodies,
        }
    }
}

#[async_trait]
impl Tool for SkillReadTool {
    fn spec(&self) -> &ToolSpec {
        &self.spec
    }
    async fn call(&self, args: Value, _ctx: ToolContext) -> ToolOutput {
        let name = args.get("name").and_then(Value::as_str).unwrap_or("");
        match self.bodies.get(name) {
            Some(body) => ToolOutput::success(body.clone()),
            None => ToolOutput::failure(format!("沒有名為「{name}」的技能"), false),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn navigate() {
        let t = UiNavigateTool::new();
        let out = t
            .call(
                json!({"target": "app", "app_id": "camera"}),
                ToolContext::new("d"),
            )
            .await;
        assert!(out.ok);
        assert_eq!(
            out.effects,
            vec![ToolEffect::Navigate(Base::App {
                app_id: "camera".into()
            })]
        );
        let out = t
            .call(
                json!({"target": "app", "app_id": "nope"}),
                ToolContext::new("d"),
            )
            .await;
        assert!(!out.ok);
    }

    #[tokio::test]
    async fn skill_read() {
        let t = SkillReadTool::new([("weather".to_string(), "# 天氣".to_string())].into());
        assert_eq!(
            t.call(json!({"name": "weather"}), ToolContext::new("d"))
                .await
                .content,
            "# 天氣"
        );
        assert!(!t.call(json!({"name": "x"}), ToolContext::new("d")).await.ok);
    }
}
