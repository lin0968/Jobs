//! 聲紋只用於喚醒。原音留在裝置，向量只在會員自己的資料列內比對。
use super::{invalid, AppState, Failure, Session, BUSY, INTERNAL};
use axum::extract::{rejection::JsonRejection, State};
use axum::http::StatusCode;
use axum::{Extension, Json};
use jobs_protocol::{VoiceSlot, WakeAction, WakeRequest, WakeSettings};
use rusqlite::{params, OptionalExtension};
use serde::{Deserialize, Serialize};
use std::sync::Arc;
use tokio::time::Instant;

const SIMILARITY: f64 = 0.53;
const MODEL: &str = "campplus-zh-en-aa3cfc16";

#[derive(Deserialize, Serialize)]
struct Print {
    slot: u8,
    name: String,
    vector: Vec<f32>,
}

#[derive(Deserialize, Serialize)]
struct Preferences {
    keyword: String,
    model: String,
    prints: Vec<Print>,
}

fn normalized(values: Vec<f32>) -> Result<Vec<f32>, Failure> {
    let sum: f64 = values.iter().map(|&x| f64::from(x).powi(2)).sum();
    if values.len() != 192 || !sum.is_finite() || sum < 1e-12 {
        return Err(invalid("聲紋資料不完整，請重新錄製"));
    }
    let length = sum.sqrt();
    Ok(values
        .into_iter()
        .map(|x| (f64::from(x) / length) as f32)
        .collect())
}

fn validate_name(slot: u8, text: &str) -> Result<String, Failure> {
    let name = text.trim();
    if !(1..=3).contains(&slot)
        || name.is_empty()
        || name.chars().count() > 20
        || name.chars().any(char::is_control)
    {
        return Err(invalid("請選擇第 1 至 3 格，名稱限 1 至 20 字"));
    }
    Ok(name.to_owned())
}

impl Preferences {
    fn apply(&mut self, action: WakeAction) -> Result<Option<bool>, Failure> {
        match action {
            WakeAction::SetKeyword { keyword } => {
                let word = keyword.split_whitespace().collect::<Vec<_>>().join(" ");
                let len = word.chars().count();
                let chinese = (2..=10).contains(&len)
                    && word.chars().all(|c| ('\u{3400}'..='\u{9fff}').contains(&c));
                let english = (2..=32).contains(&len)
                    && word.split(' ').count() <= 4
                    && word.chars().all(|c| c.is_ascii_alphabetic() || c == ' ');
                if !chinese && !english {
                    return Err(invalid("請輸入 2 至 10 個中文字，或最多 4 個英文單字"));
                }
                self.keyword = word;
            }
            WakeAction::Enroll {
                slot,
                name,
                embedding,
            } => {
                let name = validate_name(slot, &name)?;
                let vector = normalized(embedding)?;
                self.prints.retain(|p| p.slot != slot);
                self.prints.push(Print { slot, name, vector });
                self.prints.sort_by_key(|p| p.slot);
            }
            WakeAction::Rename { slot, name } => {
                let name = validate_name(slot, &name)?;
                self.prints
                    .iter_mut()
                    .find(|p| p.slot == slot)
                    .ok_or_else(|| invalid("這一格尚未錄製"))?
                    .name = name;
            }
            WakeAction::Remove { slot } => {
                if !self.prints.iter().any(|p| p.slot == slot) {
                    return Err(invalid("這一格尚未錄製"));
                }
                self.prints.retain(|p| p.slot != slot);
            }
            WakeAction::Verify { keyword, embedding } => {
                if keyword != self.keyword {
                    return Ok(Some(false));
                }
                if self.prints.is_empty() {
                    return Ok(Some(true));
                }
                let Some(embedding) = embedding else {
                    return Ok(Some(false));
                };
                let query = normalized(embedding)?;
                let matched = self.prints.iter().any(|p| {
                    p.vector.len() == query.len()
                        && p.vector
                            .iter()
                            .zip(&query)
                            .map(|(&a, &b)| f64::from(a) * f64::from(b))
                            .sum::<f64>()
                            >= SIMILARITY
                });
                return Ok(Some(matched));
            }
        }
        Ok(None)
    }
}

async fn execute(
    app: Arc<AppState>,
    session: Arc<Session>,
    request: Option<WakeRequest>,
) -> Result<Json<WakeSettings>, Failure> {
    let permit = app
        .accounts
        .slots
        .clone()
        .try_acquire_owned()
        .map_err(|_| BUSY)?;
    tokio::task::spawn_blocking(move || {
        let _permit = permit;
        let db = app.accounts.db.lock().map_err(|_| INTERNAL)?;
        if session.expires <= Instant::now() || session.cancelled.is_cancelled() {
            return Err(Failure(StatusCode::UNAUTHORIZED, "請重新登入"));
        }
        let row = db.query_row("SELECT revision, preferences FROM wake_settings WHERE account_id=?",
            [&session.id], |r| Ok((r.get::<_, u32>(0)?,r.get::<_, String>(1)?))).optional()?;
        let (mut revision, mut prefs) = match row {
            Some((rev, settings)) => (rev, serde_json::from_str(&settings).map_err(|_| INTERNAL)?),
            None => (0, Preferences { keyword: "賈維斯".into(), model: MODEL.into(), prints: vec![] }),
        };
        if prefs.model != MODEL { return Err(INTERNAL); }
        let mut matched = None;
        if let Some(req) = request {
            if req.revision != revision {
                return Err(Failure(StatusCode::CONFLICT, "設定已由其他裝置更新，請重新確認"));
            }
            matched = prefs.apply(req.action)?;
            if matched.is_none() {
                revision = revision.checked_add(1).ok_or(INTERNAL)?;
                let json = serde_json::to_string(&prefs).map_err(|_| INTERNAL)?;
                db.execute("INSERT INTO wake_settings(account_id,revision,preferences) VALUES(?,?,?)
                    ON CONFLICT(account_id) DO UPDATE SET revision=excluded.revision, preferences=excluded.preferences",
                    params![session.id, revision, json])?;
            }
        }
        let prints = prefs.prints.into_iter().map(|p| VoiceSlot { slot: p.slot, name: p.name }).collect();
        Ok(Json(WakeSettings {keyword:prefs.keyword, prints, revision, matched}))
    }).await.map_err(|_| INTERNAL)?
}

pub(crate) async fn read(
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
) -> Result<Json<WakeSettings>, Failure> {
    execute(app, session, None).await
}

pub(crate) async fn change(
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
    input: Result<Json<WakeRequest>, JsonRejection>,
) -> Result<Json<WakeSettings>, Failure> {
    let Json(req) = input.map_err(|_| invalid("請確認喚醒設定格式"))?;
    execute(app, session, Some(req)).await
}
