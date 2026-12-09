//! 對話紀錄外掛。

use std::path::PathBuf;
use std::time::{SystemTime, UNIX_EPOCH};

use async_trait::async_trait;
use serde::Serialize;
use serde_json::Value;
use tokio::io::AsyncWriteExt;

/// 一筆紀錄。
#[derive(Debug, Clone, Serialize)]
pub struct LogEntry {
    /// Unix 毫秒。
    pub ts_ms: u64,
    pub session_id: String,
    pub device_id: String,
    /// `user` | `assistant` | `router` | `tool_call` | `tool_result` | `error` | `ui_action`…
    pub kind: String,
    pub data: Value,
}

impl LogEntry {
    pub fn new(session_id: &str, device_id: &str, kind: &str, data: Value) -> Self {
        let ts_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_millis() as u64)
            .unwrap_or(0);
        Self {
            ts_ms,
            session_id: session_id.into(),
            device_id: device_id.into(),
            kind: kind.into(),
            data,
        }
    }
}

/// 對話紀錄外掛。寫入失敗不應影響對話，實作請自行吞掉錯誤並記錄日誌。
#[async_trait]
pub trait SessionLog: Send + Sync {
    async fn append(&self, entry: LogEntry);
}

/// 不記錄。
pub struct NullSessionLog;

#[async_trait]
impl SessionLog for NullSessionLog {
    async fn append(&self, _entry: LogEntry) {}
}

/// 每個 session 一個 `<dir>/<session_id>.jsonl`。
pub struct JsonlSessionLog {
    dir: PathBuf,
    lock: tokio::sync::Mutex<()>,
}

impl JsonlSessionLog {
    pub fn new(dir: impl Into<PathBuf>) -> Self {
        Self {
            dir: dir.into(),
            lock: tokio::sync::Mutex::new(()),
        }
    }

    async fn write(&self, entry: &LogEntry) -> std::io::Result<()> {
        let _guard = self.lock.lock().await;
        tokio::fs::create_dir_all(&self.dir).await?;
        let safe: String = entry
            .session_id
            .chars()
            .map(|c| {
                if c.is_ascii_alphanumeric() || c == '-' || c == '_' {
                    c
                } else {
                    '_'
                }
            })
            .collect();
        let path = self.dir.join(format!("{safe}.jsonl"));
        let mut f = tokio::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(path)
            .await?;
        let mut line = serde_json::to_string(entry).unwrap_or_default();
        line.push('\n');
        f.write_all(line.as_bytes()).await
    }
}

#[async_trait]
impl SessionLog for JsonlSessionLog {
    async fn append(&self, entry: LogEntry) {
        if let Err(e) = self.write(&entry).await {
            tracing::warn!("寫入對話紀錄失敗：{e}");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[tokio::test]
    async fn writes_jsonl() {
        let tmp = tempfile::tempdir().unwrap();
        let log = JsonlSessionLog::new(tmp.path());
        log.append(LogEntry::new("s1", "d", "user", json!({"text": "你好"})))
            .await;
        log.append(LogEntry::new("s1", "d", "assistant", json!({"text": "嗨"})))
            .await;
        let text = std::fs::read_to_string(tmp.path().join("s1.jsonl")).unwrap();
        assert_eq!(text.lines().count(), 2);
        assert!(text.contains("你好"));
    }
}
