//! HTTP 伺服器：`/ws`、`/api/*` 與 web-ui 靜態檔。

use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;

use crate::auth::{self, Session};
use axum::body::Bytes;
use axum::extract::{DefaultBodyLimit, Path, Query, State};
use axum::http::{header, StatusCode};
use axum::response::{Html, IntoResponse, Response};
use axum::routing::{any, get, post};
use axum::{middleware, Extension, Json, Router};
use jobs_core::{
    BuiltinsPlugin, JsonlSessionLog, LlmProvider, OpenAiCompatConfig, OpenAiCompatProvider,
    Runtime, RuntimeBuilder, SkillLoader, SkillsPlugin, SpeechProvider, ToolCallingLoop,
};
use jobs_protocol::{HealthResponse, UiSnapshot, PROTOCOL_VERSION};
use serde_json::json;
use tower_http::services::{ServeDir, ServeFile};
use tower_http::trace::TraceLayer;

use crate::config::Config;
use crate::state::AppState;
use crate::supervisor::Supervisor;
use crate::ws::ws_handler;

/// 使用者問「會不會一直聽」「聲音傳到哪」時，模型要能照實回答：依實際設定說明，不給無法查證的保證。
fn privacy_note(cfg: &Config) -> String {
    fn place(url: &str) -> String {
        let host = url
            .split("://")
            .nth(1)
            .unwrap_or(url)
            .split(['/', ':'])
            .next()
            .unwrap_or("");
        if matches!(host, "127.0.0.1" | "localhost" | "::1" | "[::1]") {
            "這台電腦上的模型服務（它可能在本機執行，也可能依安裝設定再轉送到雲端，這點你無法確認）"
                .into()
        } else {
            format!("網路上的服務（{host}）")
        }
    }
    let speech_url = if cfg.speech.base_url.is_empty() {
        &cfg.llm.base_url
    } else {
        &cfg.speech.base_url
    };
    format!(
        "（內部說明，不要照念；被問到隱私時用自己的話簡短回答，只說事實、不給無法查證的保證）\
         事實：麥克風只在使用者點螢幕或回答後等追問時打開（畫面右上角會出現紅色麥克風）；\
         說的話會送到{}轉成文字；文字問題送到{}回答；\
         有兩種東西要分開講，不要混在一起：\
         (1) 你的對話記憶（你「記得」的事）：只放在記憶體裡，{} 分鐘沒說話或程式重新啟動就清空，你沒有長期記住使用者的任何個人資料；\
         (2) 對話紀錄檔：對話文字另外存成這台電腦上的紀錄檔，不會自動刪除，要由管理這台電腦的人手動刪除，你自己沒辦法刪；\
         只有被問到檔案放在哪裡時才說資料夾位置：{}。\
         被問「你記得我什麼」時回答 (1)，不要列出鬧鐘或設備清單。\
         鏡頭只有在使用者要求監視畫面時才開啟。\
         不知道的事就說不知道，不要編造設定畫面或操作路徑。",
        place(speech_url),
        place(&cfg.llm.base_url),
        (cfg.conversation.history_ttl_s / 60).max(1),
        cfg.data_dir.join("sessions").display()
    )
}

/// 由設定建立 Runtime（OpenAI 相容 LLM 與語音）。
pub fn build_runtime(cfg: &Config) -> anyhow::Result<Arc<Runtime>> {
    let timeout = Duration::from_secs(cfg.llm.timeout_s.max(1));
    let opt = |s: &str| (!s.is_empty()).then(|| s.to_string());
    let llm = OpenAiCompatProvider::new(OpenAiCompatConfig {
        base_url: cfg.llm.base_url.clone(),
        api_key: opt(&cfg.llm.api_key),
        model: cfg.llm.model.clone(),
        temperature: cfg.llm.temperature,
        timeout,
        ..Default::default()
    })?;
    let speech: Option<Arc<dyn SpeechProvider>> = if cfg.speech.enabled {
        let s = &cfg.speech;
        Some(Arc::new(OpenAiCompatProvider::new(OpenAiCompatConfig {
            base_url: opt(&s.base_url).unwrap_or_else(|| cfg.llm.base_url.clone()),
            api_key: opt(&s.api_key).or_else(|| opt(&cfg.llm.api_key)),
            model: cfg.llm.model.clone(),
            temperature: None,
            stt_model: s.stt_model.clone(),
            tts_model: s.tts_model.clone(),
            voice: s.voice.clone(),
            language: opt(&s.language),
            tts_format: s.response_format.clone(),
            timeout,
        })?))
    } else {
        None
    };
    build_runtime_with(cfg, Arc::new(llm), speech)
}

/// 以指定的供應者建立 Runtime（測試時注入 MockProvider）。
pub fn build_runtime_with(
    cfg: &Config,
    llm: Arc<dyn LlmProvider>,
    speech: Option<Arc<dyn SpeechProvider>>,
) -> anyhow::Result<Arc<Runtime>> {
    let mut b = RuntimeBuilder::new();
    b.set_llm(llm)
        .set_speech(speech)
        .set_conversation_config(cfg.conversation_config())
        .set_agent_loop(Arc::new(ToolCallingLoop {
            max_steps: cfg.conversation.max_steps.max(1),
            stop_on_card: true,
            ..Default::default()
        }))
        .set_session_log(Arc::new(JsonlSessionLog::new(
            cfg.data_dir.join("sessions"),
        )));
    let base_prompt = if cfg.llm.system_prompt.trim().is_empty() {
        jobs_core::runtime::DEFAULT_SYSTEM_PROMPT.to_string()
    } else {
        cfg.llm.system_prompt.clone()
    };
    b.set_system_prompt(format!("{base_prompt}\n\n{}", privacy_note(cfg)));
    b.plugin(&BuiltinsPlugin)?;
    b.plugin(&SkillsPlugin {
        loader: SkillLoader::new(&cfg.skills_dir, cfg.data_dir.join("skills"))
            .with_interpreters(cfg.interpreters.clone())
            .with_locale(cfg.locale.clone()),
    })?;
    b.build()
}

/// 建立 axum Router。
pub fn router(state: Arc<AppState>) -> Router {
    let api = Router::new()
        .route("/auth/session", get(auth::current))
        .route("/auth/logout", post(auth::logout))
        .route(
            "/settings",
            get(auth::settings::read)
                .put(auth::settings::update)
                .layer(DefaultBodyLimit::max(16384)),
        )
        .route(
            "/wake",
            get(auth::wake::read)
                .post(auth::wake::change)
                .layer(DefaultBodyLimit::max(16384)),
        )
        .route("/ui", get(ui))
        .route(
            "/frames",
            post(frames).layer(DefaultBodyLimit::max(8 * 1024 * 1024)),
        )
        .route("/tts/{id}", get(tts))
        .route("/skills", get(skills))
        .route("/processes", get(processes))
        .route("/processes/{name}/restart", post(restart_process))
        .route("/{*rest}", any(api_not_found));

    let web_root = state.config.web_root.clone();
    let index = web_root.join("index.html");
    let app = Router::new()
        .route("/ws", get(ws_handler))
        .nest("/api", api)
        .route_layer(middleware::from_fn_with_state(state.clone(), auth::require))
        .route("/api/health", get(health))
        .route(
            "/api/auth",
            post(auth::submit).layer(DefaultBodyLimit::max(8192)),
        )
        .layer(middleware::map_response(|mut response: Response| async {
            response.headers_mut().insert(
                header::CACHE_CONTROL,
                header::HeaderValue::from_static("no-store"),
            );
            response
        }));
    let app = if index.is_file() {
        app.fallback_service(ServeDir::new(&web_root).fallback(ServeFile::new(index)))
    } else {
        tracing::warn!(dir = %web_root.display(), "找不到 web-ui 靜態檔，改顯示說明頁");
        app.fallback(placeholder)
    };
    app.layer(TraceLayer::new_for_http()).with_state(state)
}

/// 定期檢查模型服務，變更時推送畫面。
pub fn spawn_health_loop(state: Arc<AppState>) {
    let interval = Duration::from_secs(state.config.llm.health_interval_s.max(5));
    tokio::spawn(async move {
        loop {
            let ok = state.runtime.llm.health().await;
            if state.runtime.update_status(|s| s.model_online = ok) {
                tracing::info!(model_online = ok, "模型服務狀態變更");
                for c in state.conversations() {
                    c.refresh_status();
                }
            }
            tokio::select! {
                _ = tokio::time::sleep(interval) => {}
                _ = state.shutdown.cancelled() => return,
            }
        }
    });
}

/// 依設定啟動完整服務，直到 Ctrl+C。
pub async fn serve(cfg: Config) -> anyhow::Result<()> {
    let runtime = build_runtime(&cfg)?;
    let supervisor = Supervisor::new(cfg.processes.clone());
    let state = AppState::new(Arc::new(cfg.clone()), runtime, supervisor.clone())?;
    supervisor.start();
    spawn_health_loop(state.clone());

    let listener = match tokio::net::TcpListener::bind(&cfg.bind).await {
        Ok(l) => l,
        Err(e) => {
            supervisor.shutdown().await;
            anyhow::bail!("無法綁定 {}：{e}", cfg.bind);
        }
    };
    tracing::info!(
        "jobs-agent {} 已啟動：http://{}",
        jobs_core::AGENT_VERSION,
        cfg.bind
    );
    let shutdown = state.shutdown.clone();
    let result = axum::serve(listener, router(state.clone()))
        .with_graceful_shutdown(async move {
            shutdown_signal().await;
            tracing::info!("收到關閉訊號，正在結束…");
            shutdown.cancel();
        })
        .await;
    supervisor.shutdown().await;
    result?;
    Ok(())
}

async fn shutdown_signal() {
    #[cfg(unix)]
    {
        let mut term =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate()).ok();
        tokio::select! {
            _ = tokio::signal::ctrl_c() => {}
            _ = async {
                match term.as_mut() {
                    Some(t) => { t.recv().await; }
                    None => std::future::pending::<()>().await,
                }
            } => {}
        }
    }
    #[cfg(not(unix))]
    {
        let _ = tokio::signal::ctrl_c().await;
    }
}

// ───────────── handlers ─────────────

async fn health(State(app): State<Arc<AppState>>) -> Json<HealthResponse> {
    Json(HealthResponse {
        ok: true,
        agent_version: jobs_core::AGENT_VERSION.to_string(),
        protocol: PROTOCOL_VERSION,
        model_online: app.runtime.status().model_online,
    })
}

async fn ui(
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
    Query(q): Query<HashMap<String, String>>,
) -> Json<UiSnapshot> {
    let snapshot = q
        .get("device_id")
        .and_then(|id| app.conversation(&session.device(id)))
        .map(|c| c.snapshot())
        .unwrap_or_else(|| UiSnapshot {
            status: app.runtime.status(),
            ..Default::default()
        });
    Json(snapshot)
}

async fn frames(
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
    Query(q): Query<HashMap<String, String>>,
    body: Bytes,
) -> Response {
    let Some(device_id) = q.get("device_id").filter(|s| !s.is_empty()) else {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({"error": "缺少 device_id"})),
        )
            .into_response();
    };
    if body.is_empty() {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({"error": "影格是空的"})),
        )
            .into_response();
    }
    app.runtime
        .frames
        .put(session.device(device_id), body.to_vec());
    StatusCode::NO_CONTENT.into_response()
}

async fn tts(
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
    Path(id): Path<String>,
) -> Response {
    if !session.has_audio(&id) {
        return StatusCode::NOT_FOUND.into_response();
    }
    match app.runtime.tts_cache.get(&id) {
        Some(audio) => (
            [
                (header::CONTENT_TYPE, audio.content_type),
                (header::CACHE_CONTROL, "no-store".to_string()),
            ],
            audio.bytes,
        )
            .into_response(),
        None => StatusCode::NOT_FOUND.into_response(),
    }
}

async fn skills(State(app): State<Arc<AppState>>) -> Json<serde_json::Value> {
    let tools: Vec<_> = app
        .runtime
        .tools
        .iter()
        .map(|(name, t)| {
            let meta = t.meta();
            json!({
                "name": name,
                "description": t.spec().description,
                "parameters": t.spec().parameters,
                "skill": meta.skill,
                "confirm": meta.confirm,
                "long_running": meta.long_running,
            })
        })
        .collect();
    Json(json!({ "skills": app.runtime.skills, "tools": tools }))
}

async fn processes(State(app): State<Arc<AppState>>) -> Json<serde_json::Value> {
    Json(json!({ "processes": app.supervisor.list() }))
}

async fn restart_process(State(app): State<Arc<AppState>>, Path(name): Path<String>) -> Response {
    if app.supervisor.restart(&name) {
        (StatusCode::ACCEPTED, Json(json!({"ok": true}))).into_response()
    } else {
        (
            StatusCode::NOT_FOUND,
            Json(json!({"ok": false, "error": "找不到此進程"})),
        )
            .into_response()
    }
}

async fn api_not_found() -> Response {
    (StatusCode::NOT_FOUND, Json(json!({"error": "not found"}))).into_response()
}

async fn placeholder(State(app): State<Arc<AppState>>) -> Html<String> {
    Html(format!(
        r#"<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>Ssun JOBS agent</title>
<style>body{{font-family:system-ui,sans-serif;background:#0b1020;color:#e6e9f2;padding:3rem;line-height:1.7}}code{{background:#1b2340;padding:.1rem .4rem;border-radius:4px}}</style></head>
<body><h1>Ssun JOBS agent 正在執行</h1>
<p>找不到 web-ui 靜態檔：<code>{}</code></p>
<p>請先在 <code>web-ui/</code> 執行 <code>npm run build</code>，或在設定檔調整 <code>web_root</code>。</p>
<p>API：<a href="/api/health">/api/health</a>、<a href="/api/skills">/api/skills</a>、<a href="/api/processes">/api/processes</a>；WebSocket：<code>/ws</code></p>
</body></html>"#,
        app.config.web_root.display()
    ))
}
