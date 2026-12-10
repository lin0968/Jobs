//! 外掛式執行環境：`Plugin` 透過 `RuntimeBuilder` 註冊 LLM、語音、路由器、工具、agent loop、對話紀錄。

use std::sync::{Arc, RwLock};
use std::time::Duration;

use jobs_protocol::Status;

use crate::agent_loop::{AgentLoop, ToolCallingLoop};
use crate::builtin::{SkillReadTool, UiNavigateTool};
use crate::llm::{LlmProvider, ToolSpec};
use crate::media::{FrameStore, TtsCache};
use crate::router::{Router, RuleRouter};
use crate::session_log::{NullSessionLog, SessionLog};
use crate::skills::{SkillInfo, SkillLoader};
use crate::speech::SpeechProvider;
use crate::tools::{Tool, ToolRegistry};

/// 預設系統提示。
pub const DEFAULT_SYSTEM_PROMPT: &str = "你是 Ssun JOBS，一台住在使用者家中的 AI 機器人電腦。\
請用台灣繁體中文、口語、簡短地回答（通常一到兩句，適合朗讀），不要用條列、markdown 符號或內部代號。\
閒聊、講笑話、猜謎、小知識可以直接回答，對小孩要親切。\
需要切換畫面時使用 ui_navigate 工具。\
絕對不要宣稱完成了任何沒有透過工具真正完成的事；工具失敗時如實說明。\
天氣、設備狀態等事實一律重新呼叫工具取得，不可自己編造，也不要沿用先前的答案；工具查不到就照實說查不到。\
現在時間以下方提供的為準（問幾點、星期幾直接回答，不需要呼叫工具），說時間時用口語（例如「晚上八點十分」），不要念出日期格式。\
使用者的話不完整或聽起來像辨識錯誤（例如只說「鬧鐘」「那個」）時，先簡短反問想做什麼；取消或刪除東西前要確定是哪一個，不要猜。\
一句話要做好幾件事時，每一件都要呼叫工具，回答時逐一交代每件事的結果，不可以漏講。\
使用者改口（「不對」「我是說」「改成」）時，一律以最後說的為準。\
使用者只是在問（幾度、開著嗎、是不是、為什麼）時只能查詢，絕對不可以改變設定。\
「那…呢？」這類追問沿用上一題的其他條件（例如日期、房間），只換掉新說的部分。\
房間或設備聽起來不像家裡有的（可能是辨識錯字），要反問，不可以自己猜成別的房間。\
不要提議或答應你做不到的事（例如幫忙畫圖、看監視器畫面裡有誰）；打開電腦上的程式時不用切換畫面。\
「臥室也一樣」「同樣的」是把上一個動作照樣套用到新說的房間或設備。\
使用者簡短回答你剛剛的反問（例如只說「客廳」「都刪掉」）時，把答案帶回原本的要求，馬上呼叫工具做完，不要只用文字說做好了。\
沒有說房間時，直接呼叫工具、不帶 room：只有一台時工具會直接做，有好幾台工具才會回報要問哪一台；不要自己先問房間。\
使用者問「要不要穿外套」這類問題，第一句直接回答要或不要，再說理由。\
回答是給一般人看的畫面與語音：不要用 LaTeX 或 Markdown（分數寫「3分之2」或「2/3」），也不要說出程式內部的代號（例如 camera、home_butler）。\
查詢類的問題（有哪些鬧鐘、家裡哪些開著、天氣、電腦狀態）每次都要重新呼叫工具，就算剛剛問過也一樣：狀態可能變了，而且工具才會顯示清單卡。\
需要確認的動作（全部關閉、刪掉全部鬧鐘等）直接呼叫工具，系統會自己跳確認卡；不要先用文字問「要不要」，不然使用者要確認兩次。\
一句話裡有好幾件事時，每一件都要處理（該呼叫的工具都要呼叫），回答時逐件交代；沒做到的那件要明說。追問時沿用前面講過的地點、日期與設備。\
家電目前沒有定時功能：「晚上十二點開冷氣」這種指定未來時間的家電操作，不可以現在就執行，要照實說做不到，可以提議設一個提醒鬧鐘。\
使用者更正時只改錯的那一部分，其他已經做好的（例如鬧鐘）不要一起取消。\
使用者的話是語音辨識的結果，可能有同音錯字（例如「滑勢」其實是「華氏」、「按一點」其實是「暗一點」（調暗，不是調亮）、「主握」其實是「主臥」）：依上下文推斷；真的猜不出來就問「你是說…嗎？」。\
比較或問特定數字（「哪裡比較熱」「降雨機率多少」）時，第一句先講結論，不要把資料全部重念。常識題只回答被問的，不要加沒把握的細節。\
使用者指出你弄錯對象（「我說的是臥室，不是客廳」）時，除了照正確的做，也要把弄錯的那台恢復原狀，並說出來。\
只能提到工具查到的設備、房間與鬧鐘；回答設備狀態前一定要先查詢。\
需要確認的操作直接呼叫工具，系統會自動顯示確認畫面；不要先用文字詢問使用者要不要確認。\
回答中不要提到工具、技能或任何內部名稱。";

/// 對話控制器的設定。
#[derive(Debug, Clone)]
pub struct ConversationConfig {
    /// follow_up 無人說話多久後回到 idle。
    pub follow_up_timeout: Duration,
    /// listening 多久沒收到語音就回到 idle。
    pub listen_timeout: Duration,
    /// 確認卡逾時（逾時＝取消）。
    pub confirm_timeout: Duration,
    /// 失敗卡顯示多久後回到 idle。
    pub error_timeout: Duration,
    /// 沒有喇叭或 TTS 失敗時，回覆顯示多久後進入 follow_up。
    pub no_speaker_delay: Duration,
    /// 進入 follow_up 時保留上一張回覆卡（麥克風開著，畫面仍顯示結果，直到追問結束或使用者再開口）。
    pub keep_card_in_follow_up: bool,
    /// 保留在上下文中的歷史訊息數（user/assistant）。
    pub history_messages: usize,
    /// 最近幾輪保留工具呼叫與結果（其餘只留問答）。
    pub history_tool_turns: usize,
    /// 多久沒對話就清空記憶。
    pub history_ttl: Duration,
    /// 是否產生 TTS。
    pub tts_enabled: bool,
    /// 傳給工具的 `JOBS_LOCALE`。
    pub locale: String,
}

impl Default for ConversationConfig {
    fn default() -> Self {
        Self {
            follow_up_timeout: Duration::from_secs(60),
            listen_timeout: Duration::from_secs(30),
            confirm_timeout: Duration::from_secs(30),
            error_timeout: Duration::from_secs(60),
            no_speaker_delay: Duration::from_millis(3000),
            keep_card_in_follow_up: true,
            history_messages: 20,
            history_tool_turns: 3,
            history_ttl: Duration::from_secs(600),
            tts_enabled: true,
            locale: "zh-TW".into(),
        }
    }
}

/// 外掛：在建構 Runtime 時註冊元件。
pub trait Plugin: Send + Sync {
    fn name(&self) -> &str;
    fn register(&self, builder: &mut RuntimeBuilder) -> anyhow::Result<()>;
}

/// Runtime 建構器。
pub struct RuntimeBuilder {
    llm: Option<Arc<dyn LlmProvider>>,
    speech: Option<Arc<dyn SpeechProvider>>,
    routers: Vec<Arc<dyn Router>>,
    tools: ToolRegistry,
    agent_loop: Option<Arc<dyn AgentLoop>>,
    session_log: Option<Arc<dyn SessionLog>>,
    system_prompt: String,
    skills: Vec<SkillInfo>,
    conversation: ConversationConfig,
    plugins: Vec<String>,
}

impl Default for RuntimeBuilder {
    fn default() -> Self {
        Self::new()
    }
}

impl RuntimeBuilder {
    pub fn new() -> Self {
        Self {
            llm: None,
            speech: None,
            routers: vec![],
            tools: ToolRegistry::new(),
            agent_loop: None,
            session_log: None,
            system_prompt: DEFAULT_SYSTEM_PROMPT.into(),
            skills: vec![],
            conversation: ConversationConfig::default(),
            plugins: vec![],
        }
    }

    pub fn set_llm(&mut self, llm: Arc<dyn LlmProvider>) -> &mut Self {
        self.llm = Some(llm);
        self
    }
    pub fn set_speech(&mut self, speech: Option<Arc<dyn SpeechProvider>>) -> &mut Self {
        self.speech = speech;
        self
    }
    /// 加入路由器（依加入順序執行）。
    pub fn add_router(&mut self, router: Arc<dyn Router>) -> &mut Self {
        self.routers.push(router);
        self
    }
    pub fn add_tool(&mut self, tool: Arc<dyn Tool>) -> &mut Self {
        self.tools.register(tool);
        self
    }
    pub fn set_agent_loop(&mut self, agent_loop: Arc<dyn AgentLoop>) -> &mut Self {
        self.agent_loop = Some(agent_loop);
        self
    }
    pub fn set_session_log(&mut self, log: Arc<dyn SessionLog>) -> &mut Self {
        self.session_log = Some(log);
        self
    }
    pub fn set_system_prompt(&mut self, prompt: impl Into<String>) -> &mut Self {
        self.system_prompt = prompt.into();
        self
    }
    pub fn add_skill_info(&mut self, info: SkillInfo) -> &mut Self {
        self.skills.push(info);
        self
    }
    pub fn set_conversation_config(&mut self, cfg: ConversationConfig) -> &mut Self {
        self.conversation = cfg;
        self
    }
    pub fn tools(&self) -> &ToolRegistry {
        &self.tools
    }

    /// 套用外掛。
    pub fn plugin(&mut self, plugin: &dyn Plugin) -> anyhow::Result<&mut Self> {
        tracing::debug!(plugin = plugin.name(), "註冊外掛");
        plugin.register(self)?;
        self.plugins.push(plugin.name().to_string());
        Ok(self)
    }

    /// 建立 Runtime。LLM 為必要元件；沒有指定 agent loop 時使用 `ToolCallingLoop`。
    pub fn build(self) -> anyhow::Result<Arc<Runtime>> {
        let llm = self
            .llm
            .ok_or_else(|| anyhow::anyhow!("沒有註冊 LlmProvider"))?;
        let enabled: Vec<&SkillInfo> = self.skills.iter().filter(|s| s.enabled).collect();
        let mut system_prompt = self.system_prompt.clone();
        if !enabled.is_empty() {
            system_prompt.push_str("\n\n## 可用技能\n需要使用某技能時，先呼叫 skill_read(name) 讀取完整說明，再使用它的工具。\n");
            for s in enabled {
                system_prompt.push_str(&format!("- {}：{}\n", s.name, s.description.trim()));
            }
        }
        Ok(Arc::new(Runtime {
            llm,
            speech: self.speech,
            routers: self.routers,
            tools: self.tools,
            agent_loop: self
                .agent_loop
                .unwrap_or_else(|| Arc::new(ToolCallingLoop::default())),
            session_log: self.session_log.unwrap_or_else(|| Arc::new(NullSessionLog)),
            system_prompt,
            skills: self.skills,
            conversation: self.conversation,
            plugins: self.plugins,
            tts_cache: TtsCache::default(),
            frames: FrameStore::default(),
            status: RwLock::new(Status::default()),
        }))
    }
}

/// 組裝好的執行環境，由所有 Conversation 共用。
pub struct Runtime {
    pub llm: Arc<dyn LlmProvider>,
    pub speech: Option<Arc<dyn SpeechProvider>>,
    pub routers: Vec<Arc<dyn Router>>,
    pub tools: ToolRegistry,
    pub agent_loop: Arc<dyn AgentLoop>,
    pub session_log: Arc<dyn SessionLog>,
    /// 組合後的系統提示（含技能清單）。
    pub system_prompt: String,
    pub skills: Vec<SkillInfo>,
    pub conversation: ConversationConfig,
    /// 已載入的外掛名稱。
    pub plugins: Vec<String>,
    pub tts_cache: TtsCache,
    pub frames: FrameStore,
    status: RwLock<Status>,
}

impl Runtime {
    pub fn builder() -> RuntimeBuilder {
        RuntimeBuilder::new()
    }

    pub fn tool_specs(&self) -> Vec<ToolSpec> {
        self.tools.specs()
    }

    /// 目前的狀態列資訊。
    pub fn status(&self) -> Status {
        self.status.read().unwrap().clone()
    }

    /// 修改狀態列；有變更時回傳 true（呼叫端應通知各 Conversation `refresh_status`）。
    pub fn update_status(&self, f: impl FnOnce(&mut Status)) -> bool {
        let mut g = self.status.write().unwrap();
        let before = g.clone();
        f(&mut g);
        *g != before
    }
}

/// 內建外掛：`ui_navigate` 工具 + 中文規則路由器。
pub struct BuiltinsPlugin;

impl Plugin for BuiltinsPlugin {
    fn name(&self) -> &str {
        "builtins"
    }
    fn register(&self, b: &mut RuntimeBuilder) -> anyhow::Result<()> {
        b.add_tool(Arc::new(UiNavigateTool::new()));
        b.add_router(Arc::new(RuleRouter::zh_tw()));
        Ok(())
    }
}

/// 技能外掛：掃描技能資料夾，註冊子程序工具與 `skill_read`。
pub struct SkillsPlugin {
    pub loader: SkillLoader,
}

impl Plugin for SkillsPlugin {
    fn name(&self) -> &str {
        "skills"
    }
    fn register(&self, b: &mut RuntimeBuilder) -> anyhow::Result<()> {
        let loaded = self.loader.load();
        for tool in loaded.tools {
            b.add_tool(tool);
        }
        if !loaded.bodies.is_empty() {
            b.add_tool(Arc::new(SkillReadTool::new(loaded.bodies)));
        }
        for info in loaded.skills {
            if let Some(reason) = &info.disabled_reason {
                tracing::warn!(skill = %info.name, "技能未啟用：{reason}");
            } else {
                tracing::info!(skill = %info.name, tools = ?info.tools, "已載入技能");
            }
            for w in &info.warnings {
                tracing::warn!(skill = %info.name, "{w}");
            }
            b.add_skill_info(info);
        }
        Ok(())
    }
}
