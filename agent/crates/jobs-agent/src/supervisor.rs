//! 受管進程監督：啟動、記錄輸出、依策略以指數退避重啟、關閉時一併結束（含子進程樹）。

use std::process::Stdio;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde::Serialize;
use tokio::io::{AsyncBufReadExt, AsyncRead, BufReader};
use tokio::process::{Child, Command};
use tokio::sync::Notify;
use tokio::task::JoinHandle;
use tokio_util::sync::CancellationToken;

use crate::config::{ProcessSpec, RestartPolicy};

/// 進程狀態。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ProcState {
    /// 尚未啟動（autostart=false）或已停止。
    Stopped,
    Running,
    /// 等待重啟。
    Backoff,
    /// 已結束且不再重啟。
    Exited,
    /// 無法啟動。
    Failed,
}

/// `/api/processes` 的一筆資料。
#[derive(Debug, Clone, Serialize)]
pub struct ProcessStatus {
    pub name: String,
    pub command: Vec<String>,
    pub state: ProcState,
    pub pid: Option<u32>,
    pub restarts: u32,
    pub last_exit: Option<String>,
    pub autostart: bool,
    pub restart: RestartPolicy,
}

struct Managed {
    spec: ProcessSpec,
    status: Mutex<ProcessStatus>,
    restart: Notify,
}

impl Managed {
    fn set(&self, f: impl FnOnce(&mut ProcessStatus)) {
        let mut g = self.status.lock().unwrap();
        f(&mut g);
    }
}

/// 進程監督者。
pub struct Supervisor {
    procs: Vec<Arc<Managed>>,
    shutdown: CancellationToken,
    tasks: Mutex<Vec<JoinHandle<()>>>,
}

const MAX_BACKOFF: Duration = Duration::from_secs(60);
/// 執行超過這個時間就視為穩定，重設退避。
const STABLE_AFTER: Duration = Duration::from_secs(30);

impl Supervisor {
    pub fn new(specs: Vec<ProcessSpec>) -> Arc<Self> {
        let procs = specs
            .into_iter()
            .filter(|s| {
                if s.command.is_empty() {
                    tracing::warn!(process = %s.name, "command 為空，略過");
                }
                !s.command.is_empty()
            })
            .map(|spec| {
                Arc::new(Managed {
                    status: Mutex::new(ProcessStatus {
                        name: spec.name.clone(),
                        command: spec.command.clone(),
                        state: ProcState::Stopped,
                        pid: None,
                        restarts: 0,
                        last_exit: None,
                        autostart: spec.autostart,
                        restart: spec.restart,
                    }),
                    spec,
                    restart: Notify::new(),
                })
            })
            .collect();
        Arc::new(Self {
            procs,
            shutdown: CancellationToken::new(),
            tasks: Mutex::new(vec![]),
        })
    }

    /// 啟動所有監督工作（autostart=false 的進程等待手動 restart）。
    pub fn start(&self) {
        let mut tasks = self.tasks.lock().unwrap();
        for m in &self.procs {
            tasks.push(tokio::spawn(run_managed(m.clone(), self.shutdown.clone())));
        }
    }

    pub fn list(&self) -> Vec<ProcessStatus> {
        self.procs
            .iter()
            .map(|m| m.status.lock().unwrap().clone())
            .collect()
    }

    /// 重啟（或啟動）指定進程；找不到時回傳 false。
    pub fn restart(&self, name: &str) -> bool {
        match self.procs.iter().find(|m| m.spec.name == name) {
            Some(m) => {
                m.restart.notify_one();
                true
            }
            None => false,
        }
    }

    /// 結束所有受管進程並等待監督工作完成。
    pub async fn shutdown(&self) {
        self.shutdown.cancel();
        let tasks: Vec<_> = std::mem::take(&mut *self.tasks.lock().unwrap());
        for t in tasks {
            let _ = tokio::time::timeout(Duration::from_secs(10), t).await;
        }
    }
}

enum Outcome {
    Exited(std::process::ExitStatus),
    Restart,
    Shutdown,
}

async fn run_managed(m: Arc<Managed>, shutdown: CancellationToken) {
    let name = m.spec.name.clone();
    let mut failures: u32 = 0;
    let mut start_now = m.spec.autostart;
    loop {
        if !start_now {
            tokio::select! {
                _ = m.restart.notified() => { failures = 0; }
                _ = shutdown.cancelled() => return,
            }
        }
        start_now = true;
        if shutdown.is_cancelled() {
            return;
        }

        let success = match build_command(&m.spec).spawn() {
            Err(e) => {
                tracing::error!(process = %name, "無法啟動 {:?}：{e}", m.spec.command);
                m.set(|s| {
                    s.state = ProcState::Failed;
                    s.pid = None;
                    s.last_exit = Some(format!("無法啟動：{e}"));
                });
                false
            }
            Ok(mut child) => {
                let pid = child.id();
                #[cfg(windows)]
                win_job::assign(&child);
                tracing::info!(process = %name, ?pid, "已啟動");
                m.set(|s| {
                    s.state = ProcState::Running;
                    s.pid = pid;
                });
                if let Some(out) = child.stdout.take() {
                    tokio::spawn(pipe_to_log(name.clone(), "stdout", out));
                }
                if let Some(err) = child.stderr.take() {
                    tokio::spawn(pipe_to_log(name.clone(), "stderr", err));
                }
                let started = Instant::now();
                let outcome = tokio::select! {
                    s = child.wait() => match s {
                        Ok(s) => Outcome::Exited(s),
                        Err(e) => {
                            tracing::error!(process = %name, "等待進程失敗：{e}");
                            Outcome::Restart
                        }
                    },
                    _ = m.restart.notified() => Outcome::Restart,
                    _ = shutdown.cancelled() => Outcome::Shutdown,
                };
                match outcome {
                    Outcome::Shutdown => {
                        kill_tree(&mut child).await;
                        m.set(|s| {
                            s.state = ProcState::Stopped;
                            s.pid = None;
                            s.last_exit = Some("agent 關閉".into());
                        });
                        tracing::info!(process = %name, "已結束（agent 關閉）");
                        return;
                    }
                    Outcome::Restart => {
                        tracing::info!(process = %name, "手動重啟");
                        kill_tree(&mut child).await;
                        failures = 0;
                        m.set(|s| {
                            s.restarts += 1;
                            s.pid = None;
                            s.last_exit = Some("手動重啟".into());
                        });
                        continue;
                    }
                    Outcome::Exited(status) => {
                        tracing::warn!(process = %name, "已結束：{status}");
                        m.set(|s| {
                            s.pid = None;
                            s.last_exit = Some(status.to_string());
                        });
                        if started.elapsed() > STABLE_AFTER {
                            failures = 0;
                        }
                        status.success()
                    }
                }
            }
        };

        let again = match m.spec.restart {
            RestartPolicy::Always => true,
            RestartPolicy::OnFailure => !success,
            RestartPolicy::Never => false,
        };
        if !again {
            m.set(|s| {
                if s.state != ProcState::Failed {
                    s.state = ProcState::Exited;
                }
            });
            start_now = false;
            continue;
        }
        failures = failures.saturating_add(1);
        let delay = backoff(failures);
        tracing::info!(process = %name, "{} 秒後重啟", delay.as_secs_f32());
        m.set(|s| s.state = ProcState::Backoff);
        tokio::select! {
            _ = tokio::time::sleep(delay) => {}
            _ = m.restart.notified() => { failures = 0; }
            _ = shutdown.cancelled() => {
                m.set(|s| s.state = ProcState::Stopped);
                return;
            }
        }
        m.set(|s| s.restarts += 1);
    }
}

/// 指數退避：1、2、4、8… 秒，上限 60 秒。
pub fn backoff(failures: u32) -> Duration {
    let exp = failures.saturating_sub(1).min(6);
    (Duration::from_secs(1) * 2u32.pow(exp)).min(MAX_BACKOFF)
}

fn build_command(spec: &ProcessSpec) -> Command {
    // 含路徑分隔符的相對執行檔（例如 .venv/bin/python）以 cwd 為基準，避免各平台解析方式不同
    let program = std::path::Path::new(&spec.command[0]);
    let has_sep = spec.command[0].contains(['/', '\\']);
    let program = match &spec.cwd {
        Some(cwd) if has_sep && program.is_relative() => cwd.join(program),
        _ => program.to_path_buf(),
    };
    let mut cmd = Command::new(program);
    cmd.args(&spec.command[1..])
        .envs(&spec.env)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true);
    if let Some(cwd) = &spec.cwd {
        cmd.current_dir(cwd);
    }
    #[cfg(unix)]
    {
        // 自成一個 process group，關閉時可整組結束
        cmd.process_group(0);
    }
    cmd
}

/// Windows：把子進程放進「agent 結束就一併結束」的 Job Object，
/// 即使 agent 被強制結束（工作管理員、當機）也不會留下孤兒進程。
#[cfg(windows)]
mod win_job {
    use std::sync::OnceLock;

    use windows_sys::Win32::Foundation::HANDLE;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    struct Job(HANDLE);
    // SAFETY: Job Object handle 可跨執行緒使用
    unsafe impl Send for Job {}
    unsafe impl Sync for Job {}

    fn job() -> Option<&'static Job> {
        static JOB: OnceLock<Option<Job>> = OnceLock::new();
        JOB.get_or_init(|| unsafe {
            let h = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if h.is_null() {
                return None;
            }
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            let ok = SetInformationJobObject(
                h,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const core::ffi::c_void,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            // handle 刻意不關閉：agent 結束時由系統關閉，進而結束所有子進程
            (ok != 0).then_some(Job(h))
        })
        .as_ref()
    }

    pub fn assign(child: &tokio::process::Child) {
        let (Some(job), Some(raw)) = (job(), child.raw_handle()) else {
            return;
        };
        // SAFETY: 兩個 handle 都有效
        let ok = unsafe { AssignProcessToJobObject(job.0, raw as HANDLE) };
        if ok == 0 {
            tracing::debug!("無法把子進程加入 Job Object");
        }
    }
}

async fn pipe_to_log(name: String, stream: &'static str, reader: impl AsyncRead + Unpin) {
    let mut reader = BufReader::new(reader);
    let mut buf = Vec::new();
    loop {
        buf.clear();
        match reader.read_until(b'\n', &mut buf).await {
            Ok(0) | Err(_) => break,
            Ok(_) => {
                let line = String::from_utf8_lossy(&buf);
                let line = line.trim_end();
                if !line.is_empty() {
                    tracing::info!(process = %name, stream, "{line}");
                }
            }
        }
    }
}

/// 結束進程及其子進程。
async fn kill_tree(child: &mut Child) {
    #[cfg(windows)]
    if let Some(pid) = child.id() {
        let mut cmd = std::process::Command::new("taskkill");
        cmd.args(["/PID", &pid.to_string(), "/T", "/F"])
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        let _ = tokio::task::spawn_blocking(move || cmd.status()).await;
    }
    #[cfg(unix)]
    if let Some(pid) = child.id() {
        // SAFETY: 對自己建立的 process group 送訊號
        unsafe {
            libc::kill(-(pid as i32), libc::SIGTERM);
        }
        if tokio::time::timeout(Duration::from_secs(3), child.wait())
            .await
            .is_ok()
        {
            return;
        }
        unsafe {
            libc::kill(-(pid as i32), libc::SIGKILL);
        }
    }
    let _ = child.kill().await;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn backoff_grows() {
        assert_eq!(backoff(1), Duration::from_secs(1));
        assert_eq!(backoff(2), Duration::from_secs(2));
        assert_eq!(backoff(4), Duration::from_secs(8));
        assert_eq!(backoff(50), MAX_BACKOFF);
    }

    #[tokio::test]
    async fn runs_and_shuts_down() {
        let py = jobs_core::platform::default_interpreters()["python"].clone();
        let sup = Supervisor::new(vec![ProcessSpec {
            name: "sleeper".into(),
            command: vec![
                py,
                "-c".into(),
                "import time; print('hi', flush=True); time.sleep(60)".into(),
            ],
            cwd: None,
            env: Default::default(),
            autostart: true,
            restart: RestartPolicy::Always,
        }]);
        sup.start();
        for _ in 0..50 {
            if sup.list()[0].state == ProcState::Running {
                break;
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
        assert_eq!(sup.list()[0].state, ProcState::Running);
        assert!(sup.restart("sleeper"));
        assert!(!sup.restart("nope"));
        tokio::time::sleep(Duration::from_millis(500)).await;
        assert!(sup.list()[0].restarts >= 1);
        sup.shutdown().await;
        assert_eq!(sup.list()[0].state, ProcState::Stopped);
    }
}
