//! `jobs-agent` 指令列。

use std::path::PathBuf;
use std::process::ExitCode;

use clap::{Parser, Subcommand};
use jobs_agent::Config;
use jobs_core::SkillLoader;

#[derive(Parser)]
#[command(name = "jobs-agent", version, about = "Ssun JOBS 本機程式")]
struct Cli {
    /// 設定檔路徑（預設：目前目錄的 jobs.toml，不存在則使用內建預設值）
    #[arg(long, short, global = true, env = "JOBS_CONFIG")]
    config: Option<PathBuf>,
    #[command(subcommand)]
    command: Option<Cmd>,
}

#[derive(Subcommand)]
enum Cmd {
    /// 啟動服務（預設）
    Run,
    /// 掃描技能資料夾並列出結果
    CheckSkills,
    /// 印出實際生效的設定（金鑰已遮蔽）
    PrintConfig,
}

fn main() -> ExitCode {
    tracing_subscriber::fmt()
        .with_ansi(std::io::IsTerminal::is_terminal(&std::io::stdout()))
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info,tower_http=warn")),
        )
        .init();
    let cli = Cli::parse();
    let cfg = match Config::load(cli.config.as_deref()) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("錯誤：{e:#}");
            return ExitCode::FAILURE;
        }
    };
    match cli.command.unwrap_or(Cmd::Run) {
        Cmd::Run => {
            let rt = match tokio::runtime::Runtime::new() {
                Ok(rt) => rt,
                Err(e) => {
                    eprintln!("無法建立 tokio runtime：{e}");
                    return ExitCode::FAILURE;
                }
            };
            match rt.block_on(jobs_agent::serve(cfg)) {
                Ok(()) => ExitCode::SUCCESS,
                Err(e) => {
                    eprintln!("錯誤：{e:#}");
                    ExitCode::FAILURE
                }
            }
        }
        Cmd::PrintConfig => match cfg.to_redacted_toml() {
            Ok(s) => {
                println!("# 基準資料夾：{}", cfg.base_dir.display());
                print!("{s}");
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("錯誤：{e:#}");
                ExitCode::FAILURE
            }
        },
        Cmd::CheckSkills => check_skills(&cfg),
    }
}

fn check_skills(cfg: &Config) -> ExitCode {
    let loader = SkillLoader::new(&cfg.skills_dir, cfg.data_dir.join("skills"))
        .with_interpreters(cfg.interpreters.clone())
        .with_locale(cfg.locale.clone());
    println!(
        "技能資料夾：{}（平台：{}）",
        cfg.skills_dir.display(),
        loader.platform
    );
    let loaded = loader.load();
    let mut problems = 0;
    for s in &loaded.skills {
        match &s.disabled_reason {
            None => println!(
                "✔ {} {} — {} 個工具：{}",
                s.name,
                s.version,
                s.tools.len(),
                s.tools.join(", ")
            ),
            Some(r) => {
                println!("✘ {} — 停用：{r}", s.name);
                if r.contains("SKILL.md") {
                    problems += 1;
                }
            }
        }
        for w in &s.warnings {
            println!("    ⚠ {w}");
            problems += 1;
        }
    }
    println!(
        "共 {} 個技能（{} 個啟用）、{} 個工具；問題 {problems} 個",
        loaded.skills.len(),
        loaded.skills.iter().filter(|s| s.enabled).count(),
        loaded.tools.len()
    );
    if problems > 0 {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}
