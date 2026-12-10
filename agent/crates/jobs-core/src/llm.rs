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

/// 把模型的文字整理成適合顯示與朗讀的一段話：
/// 去掉 markdown 符號（`**`、`#`、條列記號、反引號）與內部 id（「（id=xxx）」），
/// 多行合併成一段（條列項目之間用「；」）。
/// 小模型常混進簡體字；顯示與朗讀前換成台灣繁體（只收常見字，避免誤轉）。
const SIMPLIFIED: &[(char, char)] = &[
    ('随', '隨'),
    ('诉', '訴'),
    ('爷', '爺'),
    ('镜', '鏡'),
    ('头', '頭'),
    ('隐', '隱'),
    ('护', '護'),
    ('传', '傳'),
    ('储', '儲'),
    ('录', '錄'),
    ('摄', '攝'),
    ('听', '聽'),
    ('声', '聲'),
    ('阳', '陽'),
    ('饼', '餅'),
    ('鸡', '雞'),
    ('鱼', '魚'),
    ('汤', '湯'),
    ('门', '門'),
    ('长', '長'),
    ('乐', '樂'),
    ('岁', '歲'),
    ('觉', '覺'),
    ('脑', '腦'),
    ('晒', '曬'),
    ('卧', '臥'),
    ('开', '開'),
    ('关', '關'),
    ('调', '調'),
    ('电', '電'),
    ('风', '風'),
    ('厅', '廳'),
    ('气', '氣'),
    ('运', '運'),
    ('吗', '嗎'),
    ('帮', '幫'),
    ('温', '溫'),
    ('设', '設'),
    ('灯', '燈'),
    ('视', '視'),
    ('机', '機'),
    ('钟', '鐘'),
    ('闹', '鬧'),
    ('时', '時'),
    ('间', '間'),
    ('么', '麼'),
    ('这', '這'),
    ('个', '個'),
    ('们', '們'),
    ('为', '為'),
    ('后', '後'),
    ('会', '會'),
    ('还', '還'),
    ('没', '沒'),
    ('说', '說'),
    ('话', '話'),
    ('请', '請'),
    ('问', '問'),
    ('题', '題'),
    ('现', '現'),
    ('经', '經'),
    ('态', '態'),
    ('确', '確'),
    ('认', '認'),
    ('动', '動'),
    ('节', '節'),
    ('盏', '盞'),
    ('湿', '濕'),
    ('点', '點'),
    ('种', '種'),
    ('应', '應'),
    ('网', '網'),
    ('络', '絡'),
    ('体', '體'),
    ('统', '統'),
    ('东', '東'),
    ('车', '車'),
    ('门', '門'),
    ('热', '熱'),
    ('书', '書'),
    ('厨', '廚'),
    ('处', '處'),
    ('样', '樣'),
    ('让', '讓'),
    ('对', '對'),
    ('错', '錯'),
    ('与', '與'),
    ('无', '無'),
    ('务', '務'),
    ('达', '達'),
    ('发', '發'),
    ('实', '實'),
    ('际', '際'),
    ('当', '當'),
    ('历', '歷'),
    ('记', '記'),
    ('录', '錄'),
    ('预', '預'),
    ('报', '報'),
    ('层', '層'),
    ('级', '級'),
    ('档', '檔'),
    ('换', '換'),
    ('线', '線'),
    ('连', '連'),
    ('断', '斷'),
    ('输', '輸'),
    ('声', '聲'),
    ('响', '響'),
    ('广', '廣'),
    ('场', '場'),
    ('楼', '樓'),
    ('闭', '閉'),
    ('启', '啟'),
    ('显', '顯'),
    ('讯', '訊'),
    ('帐', '帳'),
    ('号', '號'),
    ('码', '碼'),
    ('选', '選'),
    ('择', '擇'),
    ('项', '項'),
    ('单', '單'),
    ('双', '雙'),
    ('简', '簡'),
    ('药', '藥'),
    ('删', '刪'),
    ('饭', '飯'),
    ('从', '從'),
    ('适', '適'),
    ('画', '畫'),
    ('遥', '遙'),
    ('该', '該'),
    ('识', '識'),
];

/// 台灣不常用的大陸用語。
const MAINLAND_TERMS: &[(&str, &str)] = &[
    ("響應", "回應"),
    ("視頻", "影片"),
    ("信息", "訊息"),
    ("質量", "品質"),
    ("默認", "預設"),
    ("設置", "設定"),
    ("軟件", "軟體"),
    ("網絡", "網路"),
    ("放松", "放鬆"),
    ("智能", "智慧"),
    ("文件夾", "資料夾"),
    ("资料夹", "資料夾"),
    ("創可貼", "OK繃"),
    ("充電寶", "行動電源"),
    ("土豆", "馬鈴薯"),
    ("概率", "機率"),
];

/// 工具參數裡的字串值轉成繁體（鍵名不動）。
pub fn traditional_args(value: Value) -> Value {
    match value {
        Value::String(s) => Value::String(to_traditional(&s)),
        Value::Array(a) => Value::Array(a.into_iter().map(traditional_args).collect()),
        Value::Object(o) => Value::Object(
            o.into_iter()
                .map(|(k, v)| (k, traditional_args(v)))
                .collect(),
        ),
        other => other,
    }
}

fn to_traditional(text: &str) -> String {
    let mut text: String = text
        .chars()
        .map(|c| {
            SIMPLIFIED
                .iter()
                .find(|(s, _)| *s == c)
                .map_or(c, |(_, t)| *t)
        })
        .collect();
    for (from, to) in MAINLAND_TERMS {
        text = text.replace(from, to);
    }
    text
}

pub fn clean_speech(text: &str) -> String {
    let mut s = String::with_capacity(text.len());
    let mut rest = text;
    // 去掉（id=…）/(id=…)
    while let Some(pos) = rest.find("id=") {
        let before = &rest[..pos];
        let open = before.rfind(['（', '(']);
        let close_rel = rest[pos..].find(['）', ')']);
        match (open, close_rel) {
            (Some(o), Some(c)) if before[o..].chars().count() == 1 => {
                s.push_str(&rest[..o]);
                let end = pos + c;
                let close_len = rest[end..].chars().next().map_or(0, char::len_utf8);
                rest = &rest[end + close_len..];
            }
            _ => {
                s.push_str(&rest[..pos + 3]);
                rest = &rest[pos + 3..];
            }
        }
    }
    s.push_str(rest);
    let s = to_traditional(&strip_latex(
        &s.replace("**", "").replace("__", "").replace('`', ""),
    ));
    // 表情符號：語音念不出來、畫面字型也不一致
    let s: String = s
        .chars()
        .filter(|c| !matches!(*c as u32, 0x1F000..=0x1FAFF | 0x2600..=0x27BF | 0xFE0F))
        .collect();
    let mut out = String::new();
    for line in s.lines() {
        let line = line.trim().trim_start_matches('#').trim();
        let line = line
            .strip_prefix("- ")
            .or_else(|| line.strip_prefix("* "))
            .or_else(|| line.strip_prefix("• "))
            .unwrap_or(line)
            .trim();
        if line.is_empty() {
            continue;
        }
        if let Some(last) = out.chars().last() {
            // 分步算式（下一行以「=」開頭）接在同一行，不要用「；」切開
            if line.starts_with(['=', '＝']) {
                out.push(' ');
            } else if !"：:。！？!?，、；;—－".contains(last) {
                out.push('；');
            }
        }
        out.push_str(line);
    }
    out
}

/// 模型寫數學時常用 LaTeX（`$\frac{2}{3}$`）：畫面與語音都看不懂，換成「2/3」「×」。
fn strip_latex(text: &str) -> String {
    const FRAC: &str = "\\frac";
    let mut s = text.to_string();
    while let Some(pos) = s.find(FRAC) {
        let after = &s[pos + FRAC.len()..];
        let parse = |t: &str| -> Option<(String, usize)> {
            let t = t.strip_prefix('{')?;
            let end = t.find('}')?;
            Some((t[..end].to_string(), end + 2))
        };
        match parse(after).and_then(|(a, n)| parse(&after[n..]).map(|(b, m)| (a, b, n + m))) {
            Some((a, b, used)) => {
                // 帶分數「1\frac{5}{12}」要念成「1又5/12」，不可以變成「15/12」
                let whole = s[..pos].ends_with(|c: char| c.is_ascii_digit());
                let join = if whole { "又" } else { "" };
                s.replace_range(pos..pos + FRAC.len() + used, &format!("{join}{a}/{b}"))
            }
            None => break,
        }
    }
    s.replace("\\times", "×")
        .replace("\\cdot", "×")
        .replace("\\div", "÷")
        .replace("\\left", "")
        .replace("\\right", "")
        .replace("\\(", "")
        .replace("\\)", "")
        .replace("\\[", "")
        .replace("\\]", "")
        .replace('$', "")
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

#[cfg(test)]
mod clean_speech_tests {
    use super::clean_speech;

    #[test]
    fn removes_ids_and_markdown() {
        let t = "客廳電視已關閉。目前還有的鬧鐘：
- 今天早上七點（id=397c6d3a）
- 明天早上六點四十五分（id=96e7a85c）：起床";
        assert_eq!(
            clean_speech(t),
            "客廳電視已關閉。目前還有的鬧鐘：今天早上七點；明天早上六點四十五分：起床"
        );
        assert_eq!(
            clean_speech("**注意**：明天(id=ab)會下雨"),
            "注意：明天會下雨"
        );
        assert_eq!(
            clean_speech(
                "燈：關閉
冷氣：開著"
            ),
            "燈：關閉；冷氣：開著"
        );
    }

    #[test]
    fn latex_and_math_steps_are_readable() {
        assert_eq!(
            clean_speech("要算 $\\frac{2}{3} + \\frac{3}{4}$，答案是 $1\\frac{5}{12}$"),
            "要算 2/3 + 3/4，答案是 1又5/12"
        );
        assert_eq!(clean_speech("2 \\times 3"), "2 × 3");
        assert_eq!(clean_speech("1.25 × 0.4\n= 0.5"), "1.25 × 0.4 = 0.5");
    }

    #[test]
    fn simplified_terms_and_emoji() {
        assert_eq!(
            clean_speech("我不會開啟镜头，尊重您的隐私。"),
            "我不會開啟鏡頭，尊重您的隱私。"
        );
        assert_eq!(
            clean_speech("我只在你說話時才會響應"),
            "我只在你說話時才會回應"
        );
        assert_eq!(clean_speech("随時可以再告诉我。😊"), "隨時可以再告訴我。");
    }
}
