//! 快速路由：在呼叫 LLM 之前，以規則直接處理常見指令（換頁、取消…）。

use async_trait::async_trait;
use jobs_protocol::{app_ids, Base, Card, Phase};

/// 路由時可用的情境。
#[derive(Debug, Clone)]
pub struct RouteContext<'a> {
    /// 使用者說的話（原文）。
    pub text: &'a str,
    pub base: &'a Base,
    pub phase: Phase,
}

/// 路由器決定的動作。
#[derive(Debug, Clone, PartialEq)]
pub enum RouteAction {
    /// 切換底層畫面並關閉對話層。
    Navigate(Base),
    /// 取消目前對話。
    Cancel,
    /// 直接回覆一張卡片。
    Respond(Card),
}

/// 路由結果。
#[derive(Debug, Clone, PartialEq)]
pub enum RouteOutcome {
    Handled(RouteAction),
    PassThrough,
}

/// 路由器外掛。多個路由器依註冊順序執行，第一個 `Handled` 生效。
#[async_trait]
pub trait Router: Send + Sync {
    fn name(&self) -> &str;
    async fn route(&self, ctx: &RouteContext<'_>) -> RouteOutcome;
}

/// 換頁規則：關鍵字 → 目標畫面。
#[derive(Debug, Clone)]
pub struct NavRule {
    pub keywords: Vec<String>,
    pub target: Base,
}

/// 以中文關鍵字規則實作的路由器。
#[derive(Debug, Clone)]
pub struct RuleRouter {
    pub nav_rules: Vec<NavRule>,
    /// 換頁動詞（句子含關鍵字且含動詞，或整句就是關鍵字時才換頁）。
    pub nav_verbs: Vec<String>,
    /// 取消用語（整句以此開頭且夠短）。
    pub cancel_words: Vec<String>,
    /// 「返回」類用語 → 主畫面。
    pub back_words: Vec<String>,
    /// 超過此字數的句子不套用規則，交給模型。
    pub max_chars: usize,
}

fn strs(v: &[&str]) -> Vec<String> {
    v.iter().map(|s| s.to_string()).collect()
}

impl Default for RuleRouter {
    fn default() -> Self {
        Self::zh_tw()
    }
}

impl RuleRouter {
    /// 預設的繁體中文規則。
    pub fn zh_tw() -> Self {
        let app = |id: &str| Base::App { app_id: id.into() };
        Self {
            nav_rules: vec![
                NavRule {
                    keywords: strs(&["主畫面", "首頁", "主選單", "主頁", "應用程式清單"]),
                    target: Base::Home,
                },
                NavRule {
                    keywords: strs(&["待機畫面", "待機", "休眠", "時鐘畫面"]),
                    target: Base::Standby,
                },
                NavRule {
                    keywords: strs(&["雲監視器", "監視器", "監控畫面", "監視畫面", "攝影機畫面"]),
                    target: app(app_ids::CAMERA),
                },
                NavRule {
                    keywords: strs(&["雲端硬碟", "硬碟"]),
                    target: app(app_ids::DRIVE),
                },
                NavRule {
                    keywords: strs(&["文書處理", "文書"]),
                    target: app(app_ids::DOCS),
                },
                NavRule {
                    keywords: strs(&["智慧管家", "管家"]),
                    target: app(app_ids::HOME_BUTLER),
                },
                NavRule {
                    keywords: strs(&["個人設定", "設定頁"]),
                    target: app(app_ids::SETTINGS),
                },
            ],
            nav_verbs: strs(&[
                "打開",
                "開啟",
                "切換到",
                "切換",
                "切到",
                "進入",
                "回到",
                "回",
                "去",
                "顯示",
                "到",
                "開",
                "進",
            ]),
            cancel_words: strs(&[
                "取消",
                "算了",
                "不用了",
                "不要了",
                "不用",
                "沒事",
                "停止",
                "閉嘴",
            ]),
            back_words: strs(&[
                "返回",
                "回上一頁",
                "上一頁",
                "退出",
                "離開",
                "回去",
                "我要回去",
                "回去啦",
            ]),
            max_chars: 12,
        }
    }

    /// 新增換頁規則。
    pub fn add_nav_rule(&mut self, keywords: &[&str], target: Base) {
        self.nav_rules.push(NavRule {
            keywords: strs(keywords),
            target,
        });
    }

    /// 同步版的路由（方便測試與重用）。
    pub fn route_text(&self, text: &str) -> RouteOutcome {
        let core = clean(text);
        if core.is_empty() || core.chars().count() > self.max_chars {
            return RouteOutcome::PassThrough;
        }
        // 只有整句就是「取消／算了」（可帶語助詞）才結束對話；
        // 「取消倒數」「取消鬧鐘」是要取消某件事，要交給模型
        const FILLERS: &[&str] = &[
            "", "啦", "吧", "了", "喔", "啊", "好了", "了啦", "吧啦", "掉",
        ];
        if self.cancel_words.iter().any(|w| {
            core.strip_prefix(w.as_str())
                .is_some_and(|rest| FILLERS.contains(&rest))
        }) {
            return RouteOutcome::Handled(RouteAction::Cancel);
        }
        if self.back_words.contains(&core) {
            return RouteOutcome::Handled(RouteAction::Navigate(Base::Home));
        }
        for rule in &self.nav_rules {
            for kw in &rule.keywords {
                if let Some(pos) = core.find(kw.as_str()) {
                    let rest: String = format!("{}{}", &core[..pos], &core[pos + kw.len()..]);
                    if rest.is_empty()
                        || self
                            .nav_verbs
                            .iter()
                            .any(|v| rest == *v || rest.starts_with(v.as_str()))
                    {
                        return RouteOutcome::Handled(RouteAction::Navigate(rule.target.clone()));
                    }
                }
            }
        }
        RouteOutcome::PassThrough
    }
}

#[async_trait]
impl Router for RuleRouter {
    fn name(&self) -> &str {
        "rule_router"
    }
    async fn route(&self, ctx: &RouteContext<'_>) -> RouteOutcome {
        self.route_text(ctx.text)
    }
}

const POLITE_HEADS: [&str; 14] = [
    "請你",
    "請幫我",
    "請",
    "麻煩你",
    "麻煩",
    "可以幫我",
    "能不能幫我",
    "幫我",
    "替我",
    "給我",
    "那就",
    "我要",
    "我想",
    "嘿",
];
const POLITE_TAILS: [&str; 11] = [
    "好嗎",
    "好不好",
    "可以嗎",
    "行嗎",
    "謝謝",
    "吧",
    "喔",
    "哦",
    "啦",
    "呢",
    "一下",
];

/// 去掉標點、空白、喚醒詞與客套話，留下核心指令。
pub fn clean(text: &str) -> String {
    let mut s: String = text
        .chars()
        .filter(|c| !c.is_whitespace() && !is_punct(*c))
        .collect::<String>()
        .to_lowercase();
    for wake in ["小賈維斯", "賈維斯", "jarvis", "jobs"] {
        if let Some(rest) = s.strip_prefix(wake) {
            s = rest.to_string();
        }
    }
    for _ in 0..3 {
        for h in POLITE_HEADS {
            if s.chars().count() > h.chars().count() {
                if let Some(rest) = s.strip_prefix(h) {
                    s = rest.to_string();
                }
            }
        }
        for t in POLITE_TAILS {
            if s.chars().count() > t.chars().count() {
                if let Some(rest) = s.strip_suffix(t) {
                    s = rest.to_string();
                }
            }
        }
    }
    s
}

fn is_punct(c: char) -> bool {
    c.is_ascii_punctuation() || "，。．！？、～…「」『』：；（）—".contains(c)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn nav(text: &str) -> Option<Base> {
        match RuleRouter::zh_tw().route_text(text) {
            RouteOutcome::Handled(RouteAction::Navigate(b)) => Some(b),
            _ => None,
        }
    }

    #[test]
    fn navigation_rules() {
        assert_eq!(nav("回主畫面"), Some(Base::Home));
        assert_eq!(nav("請回到主畫面，謝謝"), Some(Base::Home));
        assert_eq!(nav("返回"), Some(Base::Home));
        assert_eq!(nav("待機"), Some(Base::Standby));
        assert_eq!(
            nav("打開雲監視器"),
            Some(Base::App {
                app_id: "camera".into()
            })
        );
        assert_eq!(
            nav("幫我開啟雲端硬碟"),
            Some(Base::App {
                app_id: "drive".into()
            })
        );
        assert_eq!(
            nav("打開文書處理"),
            Some(Base::App {
                app_id: "docs".into()
            })
        );
        assert_eq!(
            nav("智慧管家"),
            Some(Base::App {
                app_id: "home_butler".into()
            })
        );
        assert_eq!(
            nav("打開設定頁"),
            Some(Base::App {
                app_id: "settings".into()
            })
        );
        assert_eq!(nav("回到應用程式清單"), Some(Base::Home));
        assert_eq!(nav("回到時鐘畫面"), Some(Base::Standby));
        assert_eq!(nav("設定明天早上七點的鬧鐘"), None);
        // 不是換頁指令的句子交給模型
        assert_eq!(nav("雲端硬碟裡有哪些照片是上週拍的"), None);
        assert_eq!(nav("打開客廳冷氣"), None);
        assert_eq!(nav("明天天氣如何"), None);
    }

    #[test]
    fn cancel_rules() {
        let r = RuleRouter::zh_tw();
        assert_eq!(
            r.route_text("取消"),
            RouteOutcome::Handled(RouteAction::Cancel)
        );
        assert_eq!(
            r.route_text("算了啦"),
            RouteOutcome::Handled(RouteAction::Cancel)
        );
        assert_eq!(
            r.route_text("取消明天早上七點的鬧鐘"),
            RouteOutcome::PassThrough
        );
        assert_eq!(r.route_text("取消倒數"), RouteOutcome::PassThrough);
        assert_eq!(
            r.route_text("不用了"),
            RouteOutcome::Handled(RouteAction::Cancel)
        );
    }
}
