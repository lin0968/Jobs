//! 整合測試：以 MockProvider 與暫存技能資料夾啟動真正的伺服器（隨機埠）。

use std::net::SocketAddr;
use std::path::Path;
use std::sync::Arc;
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use jobs_agent::{build_runtime_with, router, AppState, Config, Supervisor};
use jobs_core::MockProvider;
use jobs_protocol::{Card, Phase, ServerMessage, PROTOCOL_VERSION};
use serde_json::{json, Value};
use tokio_tungstenite::tungstenite::Message;

type Ws =
    tokio_tungstenite::WebSocketStream<tokio_tungstenite::MaybeTlsStream<tokio::net::TcpStream>>;

struct Server {
    addr: SocketAddr,
    mock: Arc<MockProvider>,
    rt: Arc<jobs_core::Runtime>,
    _tmp: tempfile::TempDir,
}

fn write(p: &Path, s: &str) {
    std::fs::create_dir_all(p.parent().unwrap()).unwrap();
    std::fs::write(p, s).unwrap();
}

/// 建立含一個 python 工具的暫存技能資料夾。
fn make_skills(root: &Path) {
    write(
        &root.join("demo/SKILL.md"),
        "---\nname: demo\ndescription: 示範技能，設定鬧鐘\nversion: 0.1.0\nrequires:\n  runtimes: [python]\n---\n\n# 示範\n呼叫 demo_alarm 設定鬧鐘。\n",
    );
    write(
        &root.join("demo/tools/demo_alarm.json"),
        r#"{
  "name": "demo_alarm",
  "description": "設定鬧鐘",
  "parameters": {"type": "object", "properties": {"time": {"type": "string"}}, "required": ["time"]},
  "exec": {"runtime": "python", "entry": "scripts/alarm.py", "timeout_ms": 15000}
}"#,
    );
    write(
        &root.join("demo/scripts/alarm.py"),
        r#"import json, sys
args = json.loads(sys.stdin.readline())
print(json.dumps({"type": "log", "level": "info", "message": "setting alarm"}))
print(json.dumps({"type": "result", "ok": True, "content": "alarm set " + args["time"],
                  "card": {"kind": "quick_done", "title": "鬧鐘已設定", "value": args["time"],
                           "caption": "明天早上", "icon": "alarm"}}, ensure_ascii=False))
"#,
    );
}

async fn start() -> Server {
    let tmp = tempfile::tempdir().unwrap();
    make_skills(&tmp.path().join("skills"));
    let mut cfg = Config {
        bind: "127.0.0.1:0".into(),
        skills_dir: "skills".into(),
        web_root: "no-dist".into(),
        ..Default::default()
    };
    cfg.conversation.no_speaker_delay_ms = 200;
    cfg.conversation.keep_card_in_follow_up = false;
    cfg.conversation.follow_up_timeout_s = 1;
    cfg.resolve_paths(tmp.path());
    let mock = Arc::new(MockProvider::new());
    let rt = build_runtime_with(&cfg, mock.clone(), Some(mock.clone())).unwrap();
    assert!(rt.tools.get("demo_alarm").is_some(), "應載入 python 工具");
    let state = AppState::new(Arc::new(cfg), rt.clone(), Supervisor::new(vec![]));
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, router(state)).await.unwrap();
    });
    Server {
        addr,
        mock,
        rt,
        _tmp: tmp,
    }
}

async fn connect(addr: SocketAddr) -> Ws {
    let (ws, _) = tokio_tungstenite::connect_async(format!("ws://{addr}/ws"))
        .await
        .unwrap();
    ws
}

async fn send(ws: &mut Ws, v: Value) {
    ws.send(Message::Text(v.to_string().into())).await.unwrap();
}

async fn recv(ws: &mut Ws) -> Option<ServerMessage> {
    loop {
        let msg = tokio::time::timeout(Duration::from_secs(10), ws.next())
            .await
            .expect("等待訊息逾時")?;
        match msg.ok()? {
            Message::Text(t) => {
                return Some(serde_json::from_str(t.as_str()).expect("無法解析 ServerMessage"))
            }
            Message::Close(_) => return None,
            _ => continue,
        }
    }
}

async fn wait_phase(ws: &mut Ws, phase: Phase) -> jobs_protocol::UiSnapshot {
    loop {
        match recv(ws).await {
            Some(ServerMessage::Ui { ui }) if ui.conversation.phase == phase => return ui,
            Some(_) => continue,
            None => panic!("連線在等待 {phase:?} 時關閉"),
        }
    }
}

fn hello(device: &str, protocol: u32, mic: bool) -> Value {
    json!({
        "type": "hello", "protocol": protocol, "role": "body", "device_id": device,
        "capabilities": {"mic": mic, "camera": false, "speaker": false, "touch": true},
        "screen": {"width": 1280, "height": 800}
    })
}

#[tokio::test]
async fn hello_welcome_and_ping() {
    let s = start().await;
    let mut ws = connect(s.addr).await;
    send(&mut ws, hello("tablet-1", PROTOCOL_VERSION, false)).await;
    match recv(&mut ws).await {
        Some(ServerMessage::Welcome {
            protocol,
            ui,
            session_id,
            ..
        }) => {
            assert_eq!(protocol, PROTOCOL_VERSION);
            assert!(!session_id.is_empty());
            assert_eq!(ui.conversation.phase, Phase::Idle);
        }
        other => panic!("預期 welcome，收到 {other:?}"),
    }
    send(&mut ws, json!({"type": "ping", "t": 123.5})).await;
    assert_eq!(recv(&mut ws).await, Some(ServerMessage::Pong { t: 123.5 }));
}

#[tokio::test]
async fn version_mismatch_is_rejected() {
    let s = start().await;
    let mut ws = connect(s.addr).await;
    send(&mut ws, hello("tablet-1", PROTOCOL_VERSION + 1, false)).await;
    match recv(&mut ws).await {
        Some(ServerMessage::Error { code, .. }) => assert_eq!(code, "protocol_mismatch"),
        other => panic!("預期 error，收到 {other:?}"),
    }
    assert_eq!(recv(&mut ws).await, None, "之後應關閉連線");
}

#[tokio::test]
async fn wake_listens_and_captures() {
    let s = start().await;
    let mut ws = connect(s.addr).await;
    send(&mut ws, hello("tablet-2", PROTOCOL_VERSION, true)).await;
    assert!(matches!(
        recv(&mut ws).await,
        Some(ServerMessage::Welcome { .. })
    ));
    send(&mut ws, json!({"type": "ui_action", "action": "wake"})).await;
    match recv(&mut ws).await {
        Some(ServerMessage::Ui { ui }) => assert_eq!(ui.conversation.phase, Phase::Listening),
        other => panic!("預期 ui(listening)，收到 {other:?}"),
    }
    assert_eq!(
        recv(&mut ws).await,
        Some(ServerMessage::Capture {
            mic: true,
            camera: false,
            camera_interval_ms: None
        })
    );
}

#[tokio::test]
async fn user_text_responds() {
    let s = start().await;
    s.mock.push_text("你好，我是 JOBS。");
    let mut ws = connect(s.addr).await;
    send(&mut ws, hello("tablet-3", PROTOCOL_VERSION, false)).await;
    recv(&mut ws).await;
    send(&mut ws, json!({"type": "user_text", "text": "你好"})).await;
    let ui = wait_phase(&mut ws, Phase::Thinking).await;
    assert_eq!(ui.conversation.transcript.as_deref(), Some("你好"));
    let ui = wait_phase(&mut ws, Phase::Responding).await;
    assert_eq!(
        ui.conversation.card,
        Some(Card::Speech {
            text: "你好，我是 JOBS。".into()
        })
    );
    wait_phase(&mut ws, Phase::FollowUp).await;
}

#[tokio::test]
async fn python_skill_tool_card() {
    let s = start().await;
    s.mock
        .push_tool_call("demo_alarm", json!({"time": "07:00"}));
    let mut ws = connect(s.addr).await;
    send(&mut ws, hello("tablet-4", PROTOCOL_VERSION, false)).await;
    recv(&mut ws).await;
    send(
        &mut ws,
        json!({"type": "user_text", "text": "明天早上七點叫我起床"}),
    )
    .await;
    let ui = wait_phase(&mut ws, Phase::Responding).await;
    match ui.conversation.card {
        Some(Card::QuickDone { title, value, .. }) => {
            assert_eq!(title, "鬧鐘已設定");
            assert_eq!(value, "07:00");
        }
        other => panic!("預期 quick_done 卡，收到 {other:?}"),
    }
    // 系統提示只列技能名稱與描述
    let req = &s.mock.requests()[0];
    let system = req.messages[0].content.clone().unwrap();
    assert!(system.contains("demo：示範技能"));
    assert!(!system.contains("呼叫 demo_alarm 設定鬧鐘"));
    assert!(req.tools.iter().any(|t| t.name == "skill_read"));
}

#[tokio::test]
async fn audio_stream_goes_to_stt() {
    let s = start().await;
    s.mock.set_transcript("回主畫面");
    let mut ws = connect(s.addr).await;
    send(&mut ws, hello("tablet-5", PROTOCOL_VERSION, true)).await;
    recv(&mut ws).await;
    send(
        &mut ws,
        json!({"type": "audio_start", "stream_id": "s1", "sample_rate": 16000, "channels": 1, "encoding": "pcm_s16le"}),
    )
    .await;
    ws.send(Message::Binary(vec![0u8; 3200].into()))
        .await
        .unwrap();
    send(
        &mut ws,
        json!({"type": "audio_end", "stream_id": "s1", "reason": "vad"}),
    )
    .await;
    wait_phase(&mut ws, Phase::Thinking).await;
    let ui = wait_phase(&mut ws, Phase::Idle).await;
    assert_eq!(ui.base, jobs_protocol::Base::Home);
}

#[tokio::test]
async fn http_endpoints() {
    let s = start().await;
    let http = reqwest::Client::new();
    let base = format!("http://{}", s.addr);
    let health: Value = http
        .get(format!("{base}/api/health"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(health["ok"], true);
    assert_eq!(health["protocol"], PROTOCOL_VERSION);

    let skills: Value = http
        .get(format!("{base}/api/skills"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(skills["skills"][0]["name"], "demo");
    assert!(skills["tools"]
        .as_array()
        .unwrap()
        .iter()
        .any(|t| t["name"] == "demo_alarm"));

    let r = http
        .post(format!("{base}/api/frames?device_id=cam-1"))
        .header("content-type", "image/jpeg")
        .body(vec![0xFFu8, 0xD8, 0xFF, 0xD9])
        .send()
        .await
        .unwrap();
    assert_eq!(r.status(), 204);
    assert_eq!(s.rt.frames.latest("cam-1").unwrap().jpeg.len(), 4);

    let ui: Value = http
        .get(format!("{base}/api/ui?device_id=none"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(ui["base"]["kind"], "standby");
    assert_eq!(
        http.get(format!("{base}/api/tts/nope"))
            .send()
            .await
            .unwrap()
            .status(),
        404
    );
    assert_eq!(
        http.get(format!("{base}/api/nope"))
            .send()
            .await
            .unwrap()
            .status(),
        404
    );
    let procs: Value = http
        .get(format!("{base}/api/processes"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(procs["processes"].as_array().unwrap().is_empty());
    assert_eq!(
        http.post(format!("{base}/api/processes/x/restart"))
            .send()
            .await
            .unwrap()
            .status(),
        404
    );
    // 沒有 web-ui/dist 時顯示說明頁
    let page = http
        .get(format!("{base}/"))
        .send()
        .await
        .unwrap()
        .text()
        .await
        .unwrap();
    assert!(page.contains("Ssun JOBS agent"));
}
