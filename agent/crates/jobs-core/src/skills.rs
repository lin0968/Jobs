//! 技能載入器：掃描 skills 資料夾，解析 `SKILL.md` frontmatter 與 `tools/*.json`（見 skills/SPEC.md）。

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::llm::ToolSpec;
use crate::platform::{current_platform, default_interpreters};
use crate::subprocess::SubprocessTool;
use crate::tools::ToolMeta;

/// SKILL.md 的 frontmatter。
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct SkillManifest {
    pub name: String,
    pub description: String,
    pub version: String,
    #[serde(default)]
    pub platforms: Option<Vec<String>>,
    #[serde(default)]
    pub requires: Requires,
    #[serde(default)]
    pub tags: Vec<String>,
}

/// 技能需求。
#[derive(Debug, Clone, Default, Deserialize, Serialize)]
pub struct Requires {
    #[serde(default)]
    pub runtimes: Vec<String>,
    #[serde(default)]
    pub env: Vec<String>,
}

/// `tools/<name>.json` 的內容。
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct ToolDefinition {
    pub name: String,
    pub description: String,
    pub parameters: Value,
    pub exec: ExecSpec,
    #[serde(default)]
    pub confirm: bool,
    #[serde(default)]
    pub confirm_template: Option<String>,
    #[serde(default)]
    pub long_running: bool,
    #[serde(default)]
    pub platforms: Option<Vec<String>>,
}

/// 工具執行方式。
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct ExecSpec {
    /// `python` | `node` | `bin`
    pub runtime: String,
    pub entry: String,
    #[serde(default)]
    pub args: Vec<String>,
    #[serde(default)]
    pub timeout_ms: Option<u64>,
}

/// 預設工具逾時。
pub const DEFAULT_TOOL_TIMEOUT_MS: u64 = 30_000;

/// 載入結果中的一個技能（給 `/api/skills` 與 `check-skills` 用）。
#[derive(Debug, Clone, Serialize)]
pub struct SkillInfo {
    pub name: String,
    pub description: String,
    pub version: String,
    pub dir: PathBuf,
    pub tags: Vec<String>,
    pub enabled: bool,
    pub disabled_reason: Option<String>,
    /// 已註冊的工具名稱。
    pub tools: Vec<String>,
    /// 非致命的問題（例如某工具不支援此平台）。
    pub warnings: Vec<String>,
}

/// 掃描結果。
#[derive(Default)]
pub struct LoadedSkills {
    pub skills: Vec<SkillInfo>,
    pub tools: Vec<Arc<SubprocessTool>>,
    /// 已啟用技能的 SKILL.md 本文（不含 frontmatter），給 `skill_read` 用。
    pub bodies: BTreeMap<String, String>,
}

/// 技能載入器。
#[derive(Debug, Clone)]
pub struct SkillLoader {
    pub skills_dir: PathBuf,
    /// 技能專屬資料夾的上層（實際為 `<data_dir>/<skill>`）。
    pub data_dir: PathBuf,
    pub platform: String,
    pub interpreters: BTreeMap<String, String>,
    pub locale: String,
}

impl SkillLoader {
    pub fn new(skills_dir: impl Into<PathBuf>, data_dir: impl Into<PathBuf>) -> Self {
        Self {
            skills_dir: skills_dir.into(),
            data_dir: data_dir.into(),
            platform: current_platform().to_string(),
            interpreters: default_interpreters(),
            locale: "zh-TW".into(),
        }
    }

    pub fn with_interpreters(mut self, map: BTreeMap<String, String>) -> Self {
        self.interpreters.extend(map);
        self
    }

    pub fn with_locale(mut self, locale: impl Into<String>) -> Self {
        self.locale = locale.into();
        self
    }

    pub fn with_platform(mut self, platform: impl Into<String>) -> Self {
        self.platform = platform.into();
        self
    }

    /// 掃描並載入所有技能。個別技能有問題時只停用該技能，不會整體失敗。
    pub fn load(&self) -> LoadedSkills {
        let mut out = LoadedSkills::default();
        let entries = match std::fs::read_dir(&self.skills_dir) {
            Ok(e) => e,
            Err(e) => {
                tracing::warn!(dir = %self.skills_dir.display(), "無法讀取技能資料夾：{e}");
                return out;
            }
        };
        let mut dirs: Vec<PathBuf> = entries
            .filter_map(|e| e.ok())
            .map(|e| e.path())
            .filter(|p| p.is_dir())
            .filter(|p| {
                let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
                !name.starts_with('_') && !name.starts_with('.')
            })
            .filter(|p| p.join("SKILL.md").is_file())
            .collect();
        dirs.sort();
        for dir in dirs {
            self.load_one(&dir, &mut out);
        }
        out
    }

    fn load_one(&self, dir: &Path, out: &mut LoadedSkills) {
        let folder = dir
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("")
            .to_string();
        let abs_dir = std::fs::canonicalize(dir)
            .map(strip_unc)
            .unwrap_or_else(|_| dir.to_path_buf());
        let mut info = SkillInfo {
            name: folder.clone(),
            description: String::new(),
            version: String::new(),
            dir: abs_dir.clone(),
            tags: vec![],
            enabled: false,
            disabled_reason: None,
            tools: vec![],
            warnings: vec![],
        };
        let text = match std::fs::read_to_string(dir.join("SKILL.md")) {
            Ok(t) => t,
            Err(e) => {
                info.disabled_reason = Some(format!("無法讀取 SKILL.md：{e}"));
                out.skills.push(info);
                return;
            }
        };
        let (manifest, body) = match parse_skill_md(&text) {
            Ok(v) => v,
            Err(e) => {
                info.disabled_reason = Some(format!("SKILL.md frontmatter 錯誤：{e}"));
                out.skills.push(info);
                return;
            }
        };
        info.name = manifest.name.clone();
        info.description = manifest.description.clone();
        info.version = manifest.version.clone();
        info.tags = manifest.tags.clone();
        if manifest.name != folder {
            info.warnings.push(format!(
                "name「{}」與資料夾名「{folder}」不一致",
                manifest.name
            ));
        }
        if let Some(platforms) = &manifest.platforms {
            if !platforms.iter().any(|p| p == &self.platform) {
                info.disabled_reason = Some(format!("不支援此平台（{}）", self.platform));
                out.skills.push(info);
                return;
            }
        }
        let missing: Vec<&String> = manifest
            .requires
            .env
            .iter()
            .filter(|k| {
                std::env::var(k.as_str())
                    .map(|v| v.is_empty())
                    .unwrap_or(true)
            })
            .collect();
        if !missing.is_empty() {
            let names: Vec<&str> = missing.iter().map(|s| s.as_str()).collect();
            let reason = format!("缺少環境變數：{}", names.join(", "));
            tracing::warn!(skill = %manifest.name, "技能停用：{reason}");
            info.disabled_reason = Some(reason);
            out.skills.push(info);
            return;
        }
        for rt in &manifest.requires.runtimes {
            if rt != "bin" && !self.interpreters.contains_key(rt) {
                info.warnings
                    .push(format!("未設定 runtime「{rt}」的直譯器"));
            }
        }

        let data_dir = self.data_dir.join(&manifest.name);
        let tools_dir = dir.join("tools");
        let mut tool_files: Vec<PathBuf> = std::fs::read_dir(&tools_dir)
            .map(|rd| {
                rd.filter_map(|e| e.ok())
                    .map(|e| e.path())
                    .filter(|p| p.extension().is_some_and(|x| x == "json"))
                    .collect()
            })
            .unwrap_or_default();
        tool_files.sort();
        for file in tool_files {
            match self.load_tool(&file, &abs_dir, &data_dir, &manifest.name) {
                Ok(Some(tool)) => {
                    info.tools.push(tool.spec_name().to_string());
                    out.tools.push(Arc::new(tool));
                }
                Ok(None) => {}
                Err(e) => info.warnings.push(format!("{}：{e}", file.display())),
            }
        }
        info.enabled = true;
        out.bodies.insert(manifest.name.clone(), body);
        out.skills.push(info);
    }

    fn load_tool(
        &self,
        file: &Path,
        skill_dir: &Path,
        data_dir: &Path,
        skill: &str,
    ) -> anyhow::Result<Option<SubprocessTool>> {
        let def: ToolDefinition = serde_json::from_str(&std::fs::read_to_string(file)?)?;
        if let Some(platforms) = &def.platforms {
            if !platforms.iter().any(|p| p == &self.platform) {
                tracing::info!(tool = %def.name, "工具不支援此平台，略過");
                return Ok(None);
            }
        }
        if def.parameters.get("type").and_then(|t| t.as_str()) != Some("object") {
            anyhow::bail!("parameters 必須是 type=object 的 JSON Schema");
        }
        let entry = skill_dir.join(&def.exec.entry);
        if !entry.exists() {
            anyhow::bail!("找不到 entry：{}", entry.display());
        }
        let (program, mut args) = if def.exec.runtime == "bin" {
            (entry.to_string_lossy().to_string(), vec![])
        } else {
            let interp = self
                .interpreters
                .get(&def.exec.runtime)
                .ok_or_else(|| anyhow::anyhow!("未設定 runtime「{}」的直譯器", def.exec.runtime))?;
            (interp.clone(), vec![entry.to_string_lossy().to_string()])
        };
        args.extend(def.exec.args.iter().cloned());
        Ok(Some(SubprocessTool {
            spec: ToolSpec {
                name: def.name.clone(),
                description: def.description.clone(),
                parameters: def.parameters.clone(),
            },
            meta: ToolMeta {
                confirm: def.confirm,
                confirm_template: def.confirm_template.clone(),
                long_running: def.long_running,
                skill: Some(skill.to_string()),
            },
            program,
            args,
            skill_dir: skill_dir.to_path_buf(),
            data_dir: data_dir.to_path_buf(),
            timeout: Duration::from_millis(def.exec.timeout_ms.unwrap_or(DEFAULT_TOOL_TIMEOUT_MS)),
            locale: self.locale.clone(),
            platform: self.platform.clone(),
        }))
    }
}

/// Windows 的 canonicalize 會產生 `\\?\` 前綴，部分直譯器不支援，去掉它。
fn strip_unc(p: PathBuf) -> PathBuf {
    let s = p.to_string_lossy();
    match s.strip_prefix(r"\\?\") {
        Some(rest) if !rest.starts_with("UNC") => PathBuf::from(rest),
        _ => p,
    }
}

/// 解析 SKILL.md：回傳 (frontmatter, 本文)。
pub fn parse_skill_md(text: &str) -> anyhow::Result<(SkillManifest, String)> {
    let text = text.trim_start_matches('\u{feff}');
    let normalized = text.replace("\r\n", "\n");
    let rest = normalized
        .strip_prefix("---\n")
        .ok_or_else(|| anyhow::anyhow!("檔案開頭缺少 --- frontmatter"))?;
    let end = rest
        .find("\n---")
        .ok_or_else(|| anyhow::anyhow!("frontmatter 缺少結尾 ---"))?;
    let yaml = &rest[..end];
    let after = &rest[end + 4..];
    let body = after
        .split_once('\n')
        .map(|(_, b)| b)
        .unwrap_or("")
        .trim()
        .to_string();
    let manifest: SkillManifest = serde_yaml::from_str(yaml)?;
    Ok((manifest, body))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn write(p: &Path, s: &str) {
        std::fs::create_dir_all(p.parent().unwrap()).unwrap();
        std::fs::write(p, s).unwrap();
    }

    #[test]
    fn parse_frontmatter() {
        let (m, body) = parse_skill_md(
            "---\r\nname: weather\r\ndescription: 查天氣\r\nversion: 0.1.0\r\nrequires:\r\n  env: [X]\r\n---\r\n\r\n# 天氣\r\n說明",
        )
        .unwrap();
        assert_eq!(m.name, "weather");
        assert_eq!(m.requires.env, vec!["X"]);
        assert_eq!(body, "# 天氣\n說明");
    }

    #[test]
    fn loader_filters() {
        let tmp = tempfile::tempdir().unwrap();
        let root = tmp.path();
        let tool = r#"{"name":"demo_hello","description":"d","parameters":{"type":"object","properties":{}},
            "exec":{"runtime":"python","entry":"scripts/hello.py"}}"#;
        write(
            &root.join("demo/SKILL.md"),
            "---\nname: demo\ndescription: 示範\nversion: 0.1.0\n---\n本文",
        );
        write(&root.join("demo/tools/demo_hello.json"), tool);
        write(&root.join("demo/scripts/hello.py"), "print('x')");
        write(
            &root.join("_draft/SKILL.md"),
            "---\nname: _draft\ndescription: x\nversion: 0.1.0\n---\n",
        );
        write(
            &root.join(".hidden/SKILL.md"),
            "---\nname: hidden\ndescription: x\nversion: 0.1.0\n---\n",
        );
        write(
            &root.join("other-os/SKILL.md"),
            "---\nname: other-os\ndescription: x\nversion: 0.1.0\nplatforms: [plan9]\n---\n",
        );
        write(
            &root.join("needs-env/SKILL.md"),
            "---\nname: needs-env\ndescription: x\nversion: 0.1.0\nrequires:\n  env: [JOBS_TEST_SURELY_MISSING_ENV]\n---\n",
        );
        write(&root.join("broken/SKILL.md"), "no frontmatter");
        std::fs::create_dir_all(root.join("schema")).unwrap();

        let loaded = SkillLoader::new(root, root.join("data")).load();
        let names: Vec<_> = loaded
            .skills
            .iter()
            .map(|s| (s.name.as_str(), s.enabled))
            .collect();
        assert_eq!(
            names,
            vec![
                ("broken", false),
                ("demo", true),
                ("needs-env", false),
                ("other-os", false)
            ]
        );
        assert_eq!(loaded.tools.len(), 1);
        assert_eq!(loaded.bodies.get("demo").map(String::as_str), Some("本文"));
    }
}
