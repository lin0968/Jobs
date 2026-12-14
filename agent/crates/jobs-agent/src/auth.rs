//! 帳號儲存與登入工作階段。僅在阻塞執行緒上做 SQLite 與 Argon2id 運算。
pub(crate) mod settings;
pub(crate) mod wake;

use std::collections::{HashMap, VecDeque};
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use argon2::password_hash::{PasswordHash, PasswordHasher, PasswordVerifier, SaltString};
use argon2::Argon2;
use axum::extract::{rejection::JsonRejection, Request, State};
use axum::http::{header, StatusCode};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};
use axum::{Extension, Json};
use jobs_protocol::{AuthReply, AuthRequest, Gender};
use rand_core::OsRng;
use rusqlite::{params, Connection, OptionalExtension};
use tokio::sync::Semaphore;
use tokio::time::Instant;
use tokio_util::sync::CancellationToken;
use uuid::Uuid;

use crate::state::AppState;

const SESSION_TTL: Duration = Duration::from_secs(12 * 3600);
const INVALID_LOGIN: Failure = Failure(StatusCode::UNAUTHORIZED, "登入資料或密碼不正確");
const BUSY: Failure = Failure(StatusCode::TOO_MANY_REQUESTS, "嘗試次數過多，請稍後再試");
const INTERNAL: Failure = Failure(
    StatusCode::INTERNAL_SERVER_ERROR,
    "帳號服務暫時無法使用，請稍後再試",
);

#[derive(Debug)]
pub(crate) struct Failure(StatusCode, &'static str);

impl IntoResponse for Failure {
    fn into_response(self) -> Response {
        (
            self.0,
            Json(AuthReply::Error {
                message: self.1.into(),
            }),
        )
            .into_response()
    }
}
impl From<rusqlite::Error> for Failure {
    fn from(_: rusqlite::Error) -> Self {
        INTERNAL
    }
}

fn invalid(reason: &'static str) -> Failure {
    Failure(StatusCode::BAD_REQUEST, reason)
}

fn hash_password(password: &str) -> Result<String, Failure> {
    let salt = SaltString::generate(&mut OsRng);
    Argon2::default()
        .hash_password(password.as_bytes(), &salt)
        .map(|v| v.to_string())
        .map_err(|_| INTERNAL)
}

fn new_password(password: &str, confirm: &str) -> Result<String, Failure> {
    if !(8..=128).contains(&password.chars().count()) || password.trim().is_empty() {
        return Err(invalid("密碼請輸入 8 至 128 個字元，不能全部為空白"));
    }
    if password != confirm {
        return Err(invalid("兩次輸入的密碼不一致"));
    }
    hash_password(password)
}

fn username_key(name: &str) -> Result<String, Failure> {
    if !(2..=32).contains(&name.chars().count())
        || !name.starts_with(char::is_alphabetic)
        || !name
            .chars()
            .all(|c| c.is_alphanumeric() || matches!(c, '.' | '_' | '-'))
    {
        return Err(invalid(
            "帳號須以文字開頭，可用中英文、數字、點、底線或短橫線，共 2 至 32 字",
        ));
    }
    Ok(name.to_lowercase())
}

fn email_key(value: &str) -> Result<String, Failure> {
    let email = value.trim().to_lowercase();
    if email.len() > 254
        || email.chars().any(char::is_whitespace)
        || email.contains(['<', '>'])
        || !email_address::EmailAddress::is_valid(&email)
        || !email
            .rsplit_once('@')
            .is_some_and(|(_, host)| host.contains('.'))
    {
        return Err(invalid("請輸入完整的電子信箱"));
    }
    Ok(email)
}

// 前端接受各地習慣的本地寫法，傳到伺服器時一律要有國碼。
fn phone_key(value: &str) -> Result<String, Failure> {
    let error = || invalid("請確認手機號碼和國碼");
    let digits = value.strip_prefix('+').ok_or_else(error)?;
    if digits.len() > 15 || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err(error());
    }
    let phone = phonenumber::parse(None, value).map_err(|_| error())?;
    if !matches!(
        phone.number_type(&phonenumber::metadata::DATABASE),
        phonenumber::Type::Mobile | phonenumber::Type::FixedLineOrMobile
    ) {
        return Err(error());
    }
    Ok(phone.format().mode(phonenumber::Mode::E164).to_string())
}

fn login_key(value: &str) -> Result<String, Failure> {
    let id = value.trim();
    if id.contains('@') {
        email_key(id)
    } else if id.starts_with('+') {
        phone_key(id)
    } else {
        username_key(id)
    }
}

pub(crate) struct Session {
    id: String,
    username: String,
    pub(crate) prompt: tokio::sync::watch::Receiver<String>,
    expires: Instant,
    cancelled: CancellationToken,
    audio: Mutex<VecDeque<String>>,
}

impl Session {
    pub fn device(&self, device_id: &str) -> String {
        format!("{}:{}", self.id, device_id)
    }

    pub async fn ended(&self) {
        tokio::select! {
            _ = self.cancelled.cancelled() => {},
            _ = tokio::time::sleep_until(self.expires) => {},
        }
    }

    // 只允許下載本次登入透過 WebSocket 收到的音檔，容量同 TtsCache。
    pub fn allow_audio(&self, id: &str) {
        let mut audio = self.audio.lock().unwrap();
        if audio.len() == 64 {
            audio.pop_front();
        }
        audio.push_back(id.to_owned());
    }
    pub fn has_audio(&self, id: &str) -> bool {
        self.audio.lock().unwrap().iter().any(|s| s == id)
    }
}

#[derive(Default)]
struct Attempts(HashMap<String, (Instant, u32)>);

impl Attempts {
    fn check(&mut self, key: String, max: u32, seconds: u64) -> Result<(), Failure> {
        let now = Instant::now();
        self.0.retain(|_, (until, _)| *until > now);
        let (_, count) = self
            .0
            .entry(key)
            .or_insert((now + Duration::from_secs(seconds), 0));
        if *count >= max {
            return Err(BUSY);
        }
        *count += 1;
        Ok(())
    }
}

pub(crate) struct Accounts {
    db: Mutex<Connection>,
    prompts: Mutex<HashMap<String, tokio::sync::watch::Sender<String>>>,
    sessions: Mutex<HashMap<String, Arc<Session>>>,
    attempts: Mutex<Attempts>,
    slots: Arc<Semaphore>,
    dummy: String,
}

impl Accounts {
    pub fn open(dir: &Path) -> anyhow::Result<Self> {
        std::fs::create_dir_all(dir)?;
        let file = dir.join("accounts.sqlite3");
        let db = Connection::open(&file)?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&file, std::fs::Permissions::from_mode(0o600))?;
        }
        db.execute_batch(
            "PRAGMA foreign_keys=ON;
             CREATE TABLE IF NOT EXISTS accounts (
             id TEXT PRIMARY KEY NOT NULL, username TEXT NOT NULL,
             username_key TEXT UNIQUE NOT NULL, email TEXT UNIQUE NOT NULL, phone TEXT UNIQUE NOT NULL,
             gender TEXT NOT NULL, age INTEGER NOT NULL CHECK(age BETWEEN 1 AND 120),
             password_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
             CREATE TABLE IF NOT EXISTS account_settings (
             account_id TEXT PRIMARY KEY NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
             system_prompt TEXT NOT NULL DEFAULT '', services TEXT NOT NULL DEFAULT '[]');
             CREATE TABLE IF NOT EXISTS wake_settings (
             account_id TEXT PRIMARY KEY NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
             revision INTEGER NOT NULL, preferences TEXT NOT NULL);"
        )?;
        Ok(Self {
            db: Mutex::new(db),
            prompts: Mutex::default(),
            sessions: Mutex::default(),
            attempts: Mutex::default(),
            slots: Arc::new(Semaphore::new(6)),
            dummy: hash_password(&Uuid::new_v4().to_string())
                .map_err(|_| anyhow::anyhow!("無法初始化雜湊"))?,
        })
    }

    fn find(&self, token: &str) -> Option<Arc<Session>> {
        let mut sessions = self.sessions.lock().unwrap();
        let now = Instant::now();
        sessions.retain(|_, s| s.expires > now && !s.cancelled.is_cancelled());
        sessions.get(token).cloned()
    }

    // 帳密檢查、核發和重設撤銷共用一把鎖，避免舊密碼在重設後才拿到新憑證。
    fn run(&self, input: AuthRequest) -> Result<AuthReply, Failure> {
        let db = self.db.lock().map_err(|_| INTERNAL)?;
        match input {
            AuthRequest::Register {
                username,
                email,
                phone,
                gender,
                age,
                password,
                confirm_password,
            } => {
                let username = username.trim();
                let key = username_key(username)?;
                let email = email_key(&email)?;
                let phone = phone_key(&phone)?;
                let gender = match gender {
                    Gender::Female => "female",
                    Gender::Male => "male",
                    Gender::Other => "other",
                    Gender::Undisclosed => "undisclosed",
                };
                if !(1..=120).contains(&age) {
                    return Err(invalid("年齡請輸入 1 至 120 的整數"));
                }
                let hash = new_password(&password, &confirm_password)?;
                let count = db.execute(
                    "INSERT INTO accounts(id,username,username_key,email,phone,gender,age,password_hash)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    params![Uuid::new_v4().simple().to_string(),username,key,email,phone,gender,age,hash],
                )?;
                if count == 0 {
                    return Err(Failure(
                        StatusCode::CONFLICT,
                        "帳號、信箱或手機已註冊，請改用其他資料或直接登入",
                    ));
                }
                Ok(AuthReply::Registered)
            }
            AuthRequest::Login {
                identifier,
                password,
            } => {
                let key = login_key(&identifier).map_err(|_| INVALID_LOGIN)?;
                let bucket = format!("login:{key}");
                self.attempts
                    .lock()
                    .unwrap()
                    .check(bucket.clone(), 8, 300)?;
                let row: Option<(String, String, String)> = db.query_row(
                    "SELECT id,username,password_hash FROM accounts WHERE username_key=?1 OR email=?1 OR phone=?1",
                    [key], |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
                ).optional()?;
                let hash = row.as_ref().map(|r| &r.2).unwrap_or(&self.dummy);
                let parsed = PasswordHash::new(hash).map_err(|_| INTERNAL)?;
                Argon2::default()
                    .verify_password(password.as_bytes(), &parsed)
                    .map_err(|_| INVALID_LOGIN)?;
                let (id, username, _) = row.ok_or(INVALID_LOGIN)?;
                self.attempts.lock().unwrap().0.remove(&bucket);
                let token = format!("{}{}", Uuid::new_v4().simple(), Uuid::new_v4().simple());
                let prompt = self.subscribe_prompt(&db, &id)?;
                let session = Arc::new(Session {
                    id,
                    prompt,
                    username: username.clone(),
                    expires: Instant::now() + SESSION_TTL,
                    cancelled: CancellationToken::new(),
                    audio: Mutex::default(),
                });
                let mut sessions = self.sessions.lock().unwrap();
                sessions.retain(|_, s| s.expires > Instant::now() && !s.cancelled.is_cancelled());
                sessions.insert(token.clone(), session);
                Ok(AuthReply::SignedIn { username, token })
            }
            AuthRequest::ResetPassword {
                username,
                email,
                password,
                confirm_password,
            } => {
                let key = username_key(username.trim())?;
                let email = email_key(&email)?;
                self.attempts
                    .lock()
                    .unwrap()
                    .check(format!("reset:{key}"), 4, 900)?;
                let hash = new_password(&password, &confirm_password)?;
                // 僅供有外層存取管制的部署。帳號與信箱相符不代表擁有信箱。
                let id: Option<String> = db.query_row(
                    "UPDATE accounts SET password_hash=? WHERE username_key=? AND email=? RETURNING id",
                    params![hash, key, email], |r| r.get(0)
                ).optional()?;
                let id = id.ok_or_else(|| invalid("帳號與註冊信箱不符，請重新確認"))?;
                self.sessions.lock().unwrap().retain(|_, s| {
                    if s.id == id {
                        s.cancelled.cancel();
                        return false;
                    }
                    true
                });
                Ok(AuthReply::PasswordReset)
            }
        }
    }
}

pub(crate) async fn submit(
    State(app): State<Arc<AppState>>,
    input: Result<Json<AuthRequest>, JsonRejection>,
) -> Result<Json<AuthReply>, Failure> {
    let Json(input) = input.map_err(|_| invalid("請確認必填欄位與資料格式"))?;
    app.accounts
        .attempts
        .lock()
        .unwrap()
        .check("all".into(), 90, 60)?;
    let permit = app
        .accounts
        .slots
        .clone()
        .try_acquire_owned()
        .map_err(|_| BUSY)?;
    tokio::task::spawn_blocking(move || {
        let _permit = permit;
        app.accounts.run(input).map(Json)
    })
    .await
    .map_err(|_| INTERNAL)?
}

pub(crate) async fn require(
    State(app): State<Arc<AppState>>,
    mut request: Request,
    next: Next,
) -> Response {
    let headers = request.headers();
    let token = if request.uri().path() == "/ws" {
        headers
            .get(header::SEC_WEBSOCKET_PROTOCOL)
            .and_then(|h| h.to_str().ok())
            .and_then(|v| {
                v.split(',')
                    .find_map(|part| part.trim().strip_prefix("session."))
            })
    } else {
        headers.get("x-jobs-session").and_then(|h| h.to_str().ok())
    };
    let Some(session) = token.and_then(|t| app.accounts.find(t)) else {
        return Failure(StatusCode::UNAUTHORIZED, "請重新登入").into_response();
    };
    request.extensions_mut().insert(session);
    next.run(request).await
}

pub(crate) async fn current(Extension(session): Extension<Arc<Session>>) -> Json<AuthReply> {
    Json(AuthReply::Session {
        username: session.username.clone(),
    })
}

pub(crate) async fn logout(Extension(session): Extension<Arc<Session>>) -> Json<AuthReply> {
    session.cancelled.cancel();
    Json(AuthReply::SignedOut)
}
