//! 伺服器共用狀態。

use std::collections::HashMap;
use std::sync::{Arc, Mutex};

use jobs_core::{Conversation, Runtime};
use jobs_protocol::Capabilities;
use tokio_util::sync::CancellationToken;

use crate::auth::Accounts;
use crate::config::Config;
use crate::supervisor::Supervisor;

struct DeviceEntry {
    conv: Conversation,
    connections: usize,
}

/// axum 的共用狀態。
pub struct AppState {
    pub(crate) accounts: Accounts,
    pub config: Arc<Config>,
    pub runtime: Arc<Runtime>,
    pub supervisor: Arc<Supervisor>,
    /// 關閉訊號（讓 WebSocket 連線結束，伺服器才能優雅關閉）。
    pub shutdown: CancellationToken,
    devices: Mutex<HashMap<String, DeviceEntry>>,
}

impl AppState {
    pub fn new(
        config: Arc<Config>,
        runtime: Arc<Runtime>,
        supervisor: Arc<Supervisor>,
    ) -> anyhow::Result<Arc<Self>> {
        Ok(Arc::new(Self {
            accounts: Accounts::open(&config.data_dir)?,
            config,
            runtime,
            supervisor,
            shutdown: CancellationToken::new(),
            devices: Mutex::new(HashMap::new()),
        }))
    }

    /// 裝置連線：取得（或建立）該裝置的 Conversation。
    pub fn attach(
        &self,
        device_id: &str,
        caps: Capabilities,
        prompt: tokio::sync::watch::Receiver<String>,
    ) -> Conversation {
        let mut devices = self.devices.lock().unwrap();
        let entry = devices
            .entry(device_id.to_string())
            .or_insert_with(|| DeviceEntry {
                conv: Conversation::with_prompt(self.runtime.clone(), device_id, prompt),
                connections: 0,
            });
        entry.connections += 1;
        entry.conv.set_capabilities(caps);
        entry.conv.clone()
    }

    /// 裝置斷線；最後一條連線斷開時通知 Conversation。
    pub fn detach(&self, device_id: &str) {
        let conv = {
            let mut devices = self.devices.lock().unwrap();
            match devices.get_mut(device_id) {
                Some(e) => {
                    e.connections = e.connections.saturating_sub(1);
                    (e.connections == 0).then(|| e.conv.clone())
                }
                None => None,
            }
        };
        if let Some(c) = conv {
            c.disconnected();
        }
    }

    pub fn conversation(&self, device_id: &str) -> Option<Conversation> {
        self.devices
            .lock()
            .unwrap()
            .get(device_id)
            .map(|e| e.conv.clone())
    }

    pub fn conversations(&self) -> Vec<Conversation> {
        self.devices
            .lock()
            .unwrap()
            .values()
            .map(|e| e.conv.clone())
            .collect()
    }
}
