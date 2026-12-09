//! 以子程序執行技能工具（skills/SPEC.md §4 的 JSONL 執行協定）。

use std::path::PathBuf;
use std::process::Stdio;
use std::time::Duration;

use async_trait::async_trait;
use jobs_protocol::Card;
use serde::Deserialize;
use serde_json::Value;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::Command;

use crate::llm::ToolSpec;
use crate::tools::{Tool, ToolContext, ToolMeta, ToolOutput, ToolProgress};

/// 由 `tools/*.json` 建立、以子程序執行的工具。
#[derive(Debug, Clone)]
pub struct SubprocessTool {
    pub spec: ToolSpec,
    pub meta: ToolMeta,
    /// 執行檔（直譯器或 `bin` 的 entry）。
    pub program: String,
    pub args: Vec<String>,
    /// 技能資料夾（工作目錄，`JOBS_SKILL_DIR`）。
    pub skill_dir: PathBuf,
    /// 技能專屬可寫入資料夾（`JOBS_DATA_DIR`）。
    pub data_dir: PathBuf,
    pub timeout: Duration,
    pub locale: String,
    pub platform: String,
}

/// 工具在 stdout 輸出的事件。
#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum ToolEvent {
    Progress {
        #[serde(default)]
        progress: Option<f32>,
        #[serde(default)]
        step: Option<String>,
    },
    Log {
        #[serde(default)]
        level: Option<String>,
        #[serde(default)]
        message: String,
    },
    Result {
        ok: bool,
        #[serde(default)]
        content: Option<Value>,
        #[serde(default)]
        card: Option<Value>,
        #[serde(default)]
        error: Option<String>,
        #[serde(default)]
        retryable: bool,
    },
}

enum Ending {
    Exited(std::process::ExitStatus),
    WaitFailed(std::io::Error),
    Timeout,
    Cancelled,
}

impl SubprocessTool {
    pub fn spec_name(&self) -> &str {
        &self.spec.name
    }

    async fn run(&self, args: Value, ctx: ToolContext) -> ToolOutput {
        let name = self.spec.name.clone();
        if let Err(e) = std::fs::create_dir_all(&self.data_dir) {
            tracing::warn!(tool = %name, "無法建立資料夾 {}：{e}", self.data_dir.display());
        }
        let mut cmd = Command::new(&self.program);
        cmd.args(&self.args)
            .current_dir(&self.skill_dir)
            .env("JOBS_SKILL_DIR", &self.skill_dir)
            .env("JOBS_DATA_DIR", &self.data_dir)
            .env(
                "JOBS_LOCALE",
                if ctx.locale.is_empty() {
                    &self.locale
                } else {
                    &ctx.locale
                },
            )
            .env("JOBS_PLATFORM", &self.platform)
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUNBUFFERED", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .kill_on_drop(true);
        #[cfg(windows)]
        {
            // CREATE_NO_WINDOW：不要跳出主控台視窗
            cmd.creation_flags(0x0800_0000);
        }
        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                return ToolOutput::failure(format!("無法啟動工具（{}）：{e}", self.program), false)
            }
        };

        if let Some(mut stdin) = child.stdin.take() {
            let mut line = args.to_string();
            line.push('\n');
            if let Err(e) = stdin.write_all(line.as_bytes()).await {
                tracing::warn!(tool = %name, "寫入 stdin 失敗：{e}");
            }
            drop(stdin);
        }

        if let Some(stderr) = child.stderr.take() {
            let tool = name.clone();
            tokio::spawn(async move {
                let mut lines = BufReader::new(stderr).lines();
                while let Ok(Some(line)) = lines.next_line().await {
                    tracing::info!(tool = %tool, "stderr: {line}");
                }
            });
        }

        let reader = child.stdout.take().map(|stdout| {
            let tool = name.clone();
            let ctx = ctx.clone();
            tokio::spawn(async move {
                let mut result = None;
                let mut lines = BufReader::new(stdout).lines();
                while let Ok(Some(line)) = lines.next_line().await {
                    let trimmed = line.trim();
                    if trimmed.is_empty() {
                        continue;
                    }
                    match serde_json::from_str::<ToolEvent>(trimmed) {
                        Ok(ToolEvent::Progress { progress, step }) => ctx.report(ToolProgress {
                            progress: progress.map(|p| p.clamp(0.0, 1.0)),
                            step,
                        }),
                        Ok(ToolEvent::Log { level, message }) => match level.as_deref() {
                            Some("error") => tracing::error!(tool = %tool, "{message}"),
                            Some("warn") | Some("warning") => {
                                tracing::warn!(tool = %tool, "{message}")
                            }
                            Some("debug") => tracing::debug!(tool = %tool, "{message}"),
                            _ => tracing::info!(tool = %tool, "{message}"),
                        },
                        Ok(r @ ToolEvent::Result { .. }) => result = Some(r),
                        Err(_) => tracing::debug!(tool = %tool, "stdout: {trimmed}"),
                    }
                }
                result
            })
        });

        let ending = tokio::select! {
            r = tokio::time::timeout(self.timeout, child.wait()) => match r {
                Ok(Ok(status)) => Ending::Exited(status),
                Ok(Err(e)) => Ending::WaitFailed(e),
                Err(_) => Ending::Timeout,
            },
            _ = ctx.cancel.cancelled() => Ending::Cancelled,
        };
        if matches!(ending, Ending::Timeout | Ending::Cancelled) {
            let _ = child.kill().await;
        }
        let result = match reader {
            Some(handle) => match tokio::time::timeout(Duration::from_secs(2), handle).await {
                Ok(Ok(r)) => r,
                _ => None,
            },
            None => None,
        };

        match ending {
            Ending::Cancelled => return ToolOutput::cancelled(),
            Ending::Timeout => {
                return ToolOutput::failure(
                    format!("工具執行逾時（{} 秒）", self.timeout.as_secs_f32()),
                    true,
                )
            }
            _ => {}
        }
        match result {
            Some(ToolEvent::Result {
                ok,
                content,
                card,
                error,
                retryable,
            }) => {
                let content = match content {
                    Some(Value::String(s)) => s,
                    Some(Value::Null) | None => String::new(),
                    Some(v) => v.to_string(),
                };
                let card = card.and_then(|v| match serde_json::from_value::<Card>(v) {
                    Ok(c) => Some(c),
                    Err(e) => {
                        tracing::warn!(tool = %name, "工具回傳的 card 格式錯誤，已忽略：{e}");
                        None
                    }
                });
                ToolOutput {
                    ok,
                    content,
                    card,
                    error: if ok {
                        None
                    } else {
                        Some(error.unwrap_or_else(|| "工具回報失敗".into()))
                    },
                    retryable,
                    ..Default::default()
                }
            }
            _ => match ending {
                Ending::Exited(status) if status.success() => {
                    ToolOutput::failure("工具沒有回傳結果", false)
                }
                Ending::Exited(status) => {
                    ToolOutput::failure(format!("工具異常結束（{status}）"), false)
                }
                Ending::WaitFailed(e) => {
                    ToolOutput::failure(format!("等待工具結束失敗：{e}"), false)
                }
                _ => unreachable!(),
            },
        }
    }
}

#[async_trait]
impl Tool for SubprocessTool {
    fn spec(&self) -> &ToolSpec {
        &self.spec
    }
    fn meta(&self) -> ToolMeta {
        self.meta.clone()
    }
    async fn call(&self, args: Value, ctx: ToolContext) -> ToolOutput {
        self.run(args, ctx).await
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::platform::default_interpreters;
    use serde_json::json;
    use tokio::sync::mpsc;

    fn python() -> String {
        default_interpreters()["python"].clone()
    }

    fn tool(dir: &std::path::Path, script: &str, timeout_ms: u64) -> SubprocessTool {
        std::fs::write(dir.join("t.py"), script).unwrap();
        SubprocessTool {
            spec: ToolSpec {
                name: "t".into(),
                description: "t".into(),
                parameters: json!({"type": "object"}),
            },
            meta: ToolMeta::default(),
            program: python(),
            args: vec![dir.join("t.py").to_string_lossy().to_string()],
            skill_dir: dir.to_path_buf(),
            data_dir: dir.join("data"),
            timeout: Duration::from_millis(timeout_ms),
            locale: "zh-TW".into(),
            platform: "test".into(),
        }
    }

    #[tokio::test]
    async fn jsonl_protocol() {
        let tmp = tempfile::tempdir().unwrap();
        let t = tool(
            tmp.path(),
            r#"
import json, os, sys
args = json.loads(sys.stdin.readline())
print(json.dumps({"type": "progress", "progress": 0.5, "step": "一半"}))
print(json.dumps({"type": "log", "level": "info", "message": "hi"}))
print("not json")
print(json.dumps({"type": "result", "ok": True, "content": "你好 " + args["who"] + " " + os.environ["JOBS_LOCALE"],
    "card": {"kind": "quick_done", "title": "完成", "value": 7, "icon": "check"}}, ensure_ascii=False))
"#,
            10_000,
        );
        let (tx, mut rx) = mpsc::unbounded_channel();
        let mut ctx = ToolContext::new("dev");
        ctx.progress = Some(tx);
        let out = t.call(json!({"who": "世界"}), ctx).await;
        assert!(out.ok, "{out:?}");
        assert_eq!(out.content, "你好 世界 zh-TW");
        assert!(matches!(out.card, Some(Card::QuickDone { ref value, .. }) if value == "7"));
        let p = rx.recv().await.unwrap();
        assert_eq!(p.progress, Some(0.5));
        assert!(tmp.path().join("data").is_dir());
    }

    #[tokio::test]
    async fn failure_and_timeout() {
        let tmp = tempfile::tempdir().unwrap();
        let t = tool(tmp.path(), "import sys\nsys.exit(3)\n", 10_000);
        let out = t.call(json!({}), ToolContext::new("d")).await;
        assert!(!out.ok);
        assert!(out.error.unwrap().contains("異常結束"));

        let t = tool(tmp.path(), "import time\ntime.sleep(30)\n", 300);
        let out = t.call(json!({}), ToolContext::new("d")).await;
        assert!(!out.ok && out.retryable);

        let t = tool(tmp.path(), "import time\ntime.sleep(30)\n", 30_000);
        let ctx = ToolContext::new("d");
        let cancel = ctx.cancel.clone();
        tokio::spawn(async move {
            tokio::time::sleep(Duration::from_millis(200)).await;
            cancel.cancel();
        });
        let out = t.call(json!({}), ctx).await;
        assert!(out.cancelled);
    }
}
