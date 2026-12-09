//! 設定檔（TOML）與環境變數覆寫。

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::time::Duration;

use jobs_core::platform::default_interpreters;
use jobs_core::ConversationConfig;
use serde::{Deserialize, Serialize};

/// 整體設定。所有相對路徑以設定檔所在資料夾為基準（沒有設定檔時以目前工作目錄為基準）。
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct Config {
    /// HTTP / WebSocket 綁定位址。
    pub bind: String,
    /// web-ui 靜態檔資料夾。
    pub web_root: PathBuf,
    /// 技能資料夾。
    pub skills_dir: PathBuf,
    /// 可寫入的資料夾（對話紀錄、技能資料）。
    pub data_dir: PathBuf,
    /// 語系（傳給工具的 JOBS_LOCALE）。
    pub locale: String,
    pub llm: LlmConfig,
    pub speech: SpeechConfig,
    pub conversation: ConversationSection,
    /// runtime → 直譯器執行檔。
    pub interpreters: BTreeMap<String, String>,
    /// 受管進程。
    pub processes: Vec<ProcessSpec>,
    /// 解析相對路徑用的基準資料夾（不寫入設定檔）。
    #[serde(skip)]
    pub base_dir: PathBuf,
}

impl Default for Config {
    fn default() -> Self {
        Self {
            bind: "0.0.0.0:8000".into(),
            web_root: "../web-ui/dist".into(),
            skills_dir: "../skills".into(),
            data_dir: "data".into(),
            locale: "zh-TW".into(),
            llm: LlmConfig::default(),
            speech: SpeechConfig::default(),
            conversation: ConversationSection::default(),
            interpreters: default_interpreters(),
            processes: vec![],
            base_dir: PathBuf::from("."),
        }
    }
}

/// LLM 設定（OpenAI 相容）。
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct LlmConfig {
    pub base_url: String,
    pub api_key: String,
    pub model: String,
    /// 空字串＝使用內建系統提示。
    pub system_prompt: String,
    pub temperature: Option<f32>,
    pub timeout_s: u64,
    /// 模型健康檢查間隔（秒）。
    pub health_interval_s: u64,
}

impl Default for LlmConfig {
    fn default() -> Self {
        Self {
            base_url: "http://127.0.0.1:8001/v1".into(),
            api_key: String::new(),
            model: "default".into(),
            system_prompt: String::new(),
            temperature: None,
            timeout_s: 120,
            health_interval_s: 30,
        }
    }
}

/// 語音設定（OpenAI 相容 /audio/transcriptions、/audio/speech）。
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct SpeechConfig {
    pub enabled: bool,
    /// 空字串＝沿用 llm.base_url。
    pub base_url: String,
    /// 空字串＝沿用 llm.api_key。
    pub api_key: String,
    pub stt_model: String,
    pub tts_model: String,
    pub voice: String,
    /// STT 語言提示。
    pub language: String,
    /// TTS 音檔格式。
    pub response_format: String,
}

impl Default for SpeechConfig {
    fn default() -> Self {
        Self {
            enabled: true,
            base_url: String::new(),
            api_key: String::new(),
            stt_model: "whisper-1".into(),
            tts_model: "tts-1".into(),
            voice: "alloy".into(),
            language: "zh".into(),
            response_format: "wav".into(),
        }
    }
}

/// 對話計時與推理設定。
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ConversationSection {
    pub follow_up_timeout_s: u64,
    pub listen_timeout_s: u64,
    pub confirm_timeout_s: u64,
    pub error_timeout_s: u64,
    pub no_speaker_delay_ms: u64,
    pub keep_card_in_follow_up: bool,
    pub max_steps: usize,
    pub history_messages: usize,
    pub history_tool_turns: usize,
    pub history_ttl_s: u64,
}

impl Default for ConversationSection {
    fn default() -> Self {
        Self {
            follow_up_timeout_s: 60,
            listen_timeout_s: 30,
            confirm_timeout_s: 30,
            error_timeout_s: 60,
            no_speaker_delay_ms: 3000,
            keep_card_in_follow_up: true,
            max_steps: 8,
            history_messages: 20,
            history_tool_turns: 3,
            history_ttl_s: 600,
        }
    }
}

/// 重啟策略。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "kebab-case")]
pub enum RestartPolicy {
    Always,
    #[default]
    OnFailure,
    Never,
}

/// 受管進程設定。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProcessSpec {
    pub name: String,
    /// 指令與參數，例如 `["uvicorn", "app:app", "--port", "8001"]`。
    pub command: Vec<String>,
    #[serde(default)]
    pub cwd: Option<PathBuf>,
    #[serde(default)]
    pub env: BTreeMap<String, String>,
    #[serde(default = "default_true")]
    pub autostart: bool,
    #[serde(default)]
    pub restart: RestartPolicy,
}

fn default_true() -> bool {
    true
}

impl Config {
    /// 讀取設定：指定路徑 → 該檔；未指定 → 目前目錄的 `jobs.toml`（若存在），否則使用預設值。
    /// 之後套用環境變數覆寫並解析相對路徑。
    pub fn load(path: Option<&Path>) -> anyhow::Result<Self> {
        let (mut cfg, base) = match path {
            Some(p) => {
                let text = std::fs::read_to_string(p)
                    .map_err(|e| anyhow::anyhow!("無法讀取設定檔 {}：{e}", p.display()))?;
                let cfg: Config = toml::from_str(&text)
                    .map_err(|e| anyhow::anyhow!("設定檔 {} 格式錯誤：{e}", p.display()))?;
                let base = p.parent().map(Path::to_path_buf).unwrap_or_default();
                (cfg, base)
            }
            None => {
                let default = Path::new("jobs.toml");
                if default.is_file() {
                    return Self::load(Some(default));
                }
                (Config::default(), PathBuf::new())
            }
        };
        let base = if base.as_os_str().is_empty() {
            std::env::current_dir()?
        } else {
            base
        };
        cfg.apply_env(|k| std::env::var(k).ok());
        cfg.resolve_paths(&base);
        Ok(cfg)
    }

    /// 套用環境變數覆寫（JOBS_*）。
    pub fn apply_env(&mut self, get: impl Fn(&str) -> Option<String>) {
        let set = |target: &mut String, key: &str| {
            if let Some(v) = get(key) {
                *target = v;
            }
        };
        set(&mut self.bind, "JOBS_BIND");
        set(&mut self.locale, "JOBS_LOCALE");
        set(&mut self.llm.base_url, "JOBS_LLM_BASE_URL");
        set(&mut self.llm.api_key, "JOBS_LLM_API_KEY");
        set(&mut self.llm.model, "JOBS_LLM_MODEL");
        set(&mut self.speech.base_url, "JOBS_SPEECH_BASE_URL");
        set(&mut self.speech.api_key, "JOBS_SPEECH_API_KEY");
        if let Some(v) = get("JOBS_SPEECH_ENABLED") {
            self.speech.enabled =
                matches!(v.to_ascii_lowercase().as_str(), "1" | "true" | "yes" | "on");
        }
        for (key, target) in [
            ("JOBS_WEB_ROOT", &mut self.web_root),
            ("JOBS_SKILLS_DIR", &mut self.skills_dir),
            ("JOBS_DATA_DIR", &mut self.data_dir),
        ] {
            if let Some(v) = get(key) {
                *target = PathBuf::from(v);
            }
        }
    }

    /// 把相對路徑轉成以 `base` 為基準的路徑。
    pub fn resolve_paths(&mut self, base: &Path) {
        let fix = |p: &mut PathBuf| {
            if p.is_relative() {
                *p = base.join(&*p);
            }
        };
        fix(&mut self.web_root);
        fix(&mut self.skills_dir);
        fix(&mut self.data_dir);
        for proc in &mut self.processes {
            if let Some(cwd) = &mut proc.cwd {
                fix(cwd);
            }
        }
        self.base_dir = base.to_path_buf();
    }

    /// 給 Conversation 的設定。
    pub fn conversation_config(&self) -> ConversationConfig {
        let c = &self.conversation;
        ConversationConfig {
            follow_up_timeout: Duration::from_secs(c.follow_up_timeout_s),
            listen_timeout: Duration::from_secs(c.listen_timeout_s),
            confirm_timeout: Duration::from_secs(c.confirm_timeout_s),
            error_timeout: Duration::from_secs(c.error_timeout_s),
            no_speaker_delay: Duration::from_millis(c.no_speaker_delay_ms),
            keep_card_in_follow_up: c.keep_card_in_follow_up,
            history_messages: c.history_messages,
            history_tool_turns: c.history_tool_turns,
            history_ttl: Duration::from_secs(c.history_ttl_s),
            tts_enabled: self.speech.enabled,
            locale: self.locale.clone(),
        }
    }

    /// 遮蔽金鑰後的 TOML（`print-config` 用）。
    pub fn to_redacted_toml(&self) -> anyhow::Result<String> {
        let mut c = self.clone();
        for key in [&mut c.llm.api_key, &mut c.speech.api_key] {
            if !key.is_empty() {
                *key = "***".into();
            }
        }
        Ok(toml::to_string_pretty(&c)?)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn example_config_parses() {
        let text = include_str!("../../../jobs.example.toml");
        let cfg: Config = toml::from_str(text).expect("jobs.example.toml 應可解析");
        assert_eq!(cfg.bind, "0.0.0.0:8000");
        assert!(cfg.processes.iter().any(|p| p.name == "model-server"));
    }

    #[test]
    fn env_overrides_and_paths() {
        let mut cfg = Config::default();
        cfg.apply_env(|k| match k {
            "JOBS_LLM_BASE_URL" => Some("https://api.deepseek.com/v1".into()),
            "JOBS_LLM_API_KEY" => Some("sk-test".into()),
            "JOBS_SPEECH_ENABLED" => Some("false".into()),
            _ => None,
        });
        assert_eq!(cfg.llm.base_url, "https://api.deepseek.com/v1");
        assert!(!cfg.speech.enabled);
        cfg.resolve_paths(Path::new("/opt/jobs/agent"));
        assert_eq!(
            cfg.skills_dir,
            Path::new("/opt/jobs/agent").join("../skills")
        );
        let printed = cfg.to_redacted_toml().unwrap();
        assert!(printed.contains("***") && !printed.contains("sk-test"));
    }
}
