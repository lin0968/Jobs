//! 僅以已驗證的工作階段決定會員，不接受前端指定帳號。
use super::{invalid, Accounts, AppState, Failure, Session, BUSY, INTERNAL};
use axum::extract::{rejection::JsonRejection, State};
use axum::http::StatusCode;
use axum::{Extension, Json};
use jobs_protocol::{MemberSettings, ServiceAccount, SettingsChange, PROTOCOL_VERSION};
use rusqlite::{params, Connection, OptionalExtension};
use std::sync::Arc;
use tokio::sync::watch;
use tokio::time::Instant;

impl Accounts {
    // 與儲存設定共用資料庫鎖，避免登入時訂閱到舊值。
    pub(super) fn subscribe_prompt(
        &self,
        db: &Connection,
        id: &str,
    ) -> Result<watch::Receiver<String>, Failure> {
        let mut prompts = self.prompts.lock().map_err(|_| INTERNAL)?;
        prompts.retain(|_, sender| sender.receiver_count() > 0);
        if let Some(sender) = prompts.get(id) {
            return Ok(sender.subscribe());
        }
        let text = db
            .query_row(
                "SELECT system_prompt FROM account_settings WHERE account_id=?",
                [id],
                |row| row.get::<_, String>(0),
            )
            .optional()?
            .unwrap_or_default();
        let (tx, rx) = watch::channel(text);
        prompts.insert(id.to_owned(), tx);
        Ok(rx)
    }

    fn settings(
        &self,
        session: &Session,
        change: Option<SettingsChange>,
    ) -> Result<MemberSettings, Failure> {
        let db = self.db.lock().map_err(|_| INTERNAL)?;
        if session.expires <= Instant::now() || session.cancelled.is_cancelled() {
            return Err(Failure(StatusCode::UNAUTHORIZED, "請重新登入"));
        }
        let (username,email,phone,gender,age,system_prompt,services) = db.query_row(
            "SELECT username,email,phone,gender,age,coalesce(system_prompt,''),coalesce(services,'[]')
             FROM accounts LEFT JOIN account_settings ON account_id=accounts.id WHERE accounts.id=?",
            [&session.id], |row| Ok((row.get(0)?,row.get(1)?,row.get(2)?,row.get::<_,String>(3)?,row.get(4)?,row.get(5)?,row.get::<_,String>(6)?))
        )?;
        let mut out = MemberSettings {
            username,
            email,
            phone,
            age,
            system_prompt,
            gender: serde_json::from_value(serde_json::Value::String(gender))
                .map_err(|_| INTERNAL)?,
            services: serde_json::from_str(&services).map_err(|_| INTERNAL)?,
            agent_version: jobs_core::AGENT_VERSION.into(),
            protocol: PROTOCOL_VERSION,
        };
        let Some(change) = change else { return Ok(out) };
        let update_prompt = matches!(change, SettingsChange::SetPrompt { .. });
        match change {
            SettingsChange::SetPrompt { system_prompt } => {
                if system_prompt.chars().count() > 1200 {
                    return Err(invalid("提示詞限 1200 字以內"));
                }
                out.system_prompt = system_prompt.trim().to_owned();
            }
            SettingsChange::SaveService { provider, note } => {
                if note.chars().count() > 80 || note.chars().any(char::is_control) {
                    return Err(invalid("帳號備註限 80 字以內，請勿換行"));
                }
                let note = note.trim().to_owned();
                if let Some(old) = out.services.iter_mut().find(|s| s.provider == provider) {
                    old.note = note;
                } else {
                    out.services.push(ServiceAccount { provider, note });
                }
            }
            SettingsChange::RemoveService { provider } => {
                out.services.retain(|s| s.provider != provider)
            }
        }
        let services = serde_json::to_string(&out.services).map_err(|_| INTERNAL)?;
        db.execute(
            "INSERT INTO account_settings(account_id, system_prompt, services) VALUES(?,?,?)
             ON CONFLICT(account_id) DO UPDATE SET system_prompt=excluded.system_prompt, services=excluded.services",
            params![session.id, out.system_prompt, services],
        )?;
        if update_prompt {
            if let Some(sender) = self.prompts.lock().map_err(|_| INTERNAL)?.get(&session.id) {
                sender.send_replace(out.system_prompt.clone());
            }
        }
        Ok(out)
    }
}

async fn execute(
    app: Arc<AppState>,
    session: Arc<Session>,
    change: Option<SettingsChange>,
) -> Result<Json<MemberSettings>, Failure> {
    let permit = app
        .accounts
        .slots
        .clone()
        .try_acquire_owned()
        .map_err(|_| BUSY)?;
    tokio::task::spawn_blocking(move || {
        let _permit = permit;
        app.accounts.settings(&session, change).map(Json)
    })
    .await
    .map_err(|_| INTERNAL)?
}

pub(crate) async fn read(
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
) -> Result<Json<MemberSettings>, Failure> {
    execute(app, session, None).await
}

pub(crate) async fn update(
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
    input: Result<Json<SettingsChange>, JsonRejection>,
) -> Result<Json<MemberSettings>, Failure> {
    let Json(change) = input.map_err(|_| invalid("請確認設定內容與格式"))?;
    execute(app, session, Some(change)).await
}
