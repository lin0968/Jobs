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
    let state = AppState::new(Arc::new(cfg), rt.clone(), Supervisor::new(vec![])).unwrap();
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

const PASSWORD: &str = "Example-Test-Only-29";

fn registration() -> Value {
    json!({"type":"register","username":"Tester","email":"dev@example.test",
            "phone":"+886912345678","gender":"undisclosed","age":25,
            "password":PASSWORD,"confirm_password":PASSWORD})
}

async fn auth(addr: SocketAddr, body: Value, expected: u16) -> Value {
    let res = reqwest::Client::new()
        .post(format!("http://{addr}/api/auth"))
        .json(&body)
        .send()
        .await
        .unwrap();
    assert_eq!(res.status(), expected);
    assert_eq!(res.headers()["cache-control"], "no-store");
    res.json().await.unwrap()
}

async fn sign_in(addr: SocketAddr, identifier: &str, password: &str) -> String {
    let reply = auth(
        addr,
        json!({"type":"login","identifier":identifier,"password":password}),
        200,
    )
    .await;
    reply["token"].as_str().unwrap().to_string()
}

async fn member(addr: SocketAddr) -> String {
    auth(addr, registration(), 200).await;
    sign_in(addr, "Tester", PASSWORD).await
}

fn client(token: &str) -> reqwest::Client {
    let mut headers = reqwest::header::HeaderMap::new();
    headers.insert("x-jobs-session", token.parse().unwrap());
    reqwest::Client::builder()
        .default_headers(headers)
        .build()
        .unwrap()
}

async fn connect_as(addr: SocketAddr, token: &str) -> Ws {
    use tokio_tungstenite::tungstenite::client::IntoClientRequest;
    let mut req = format!("ws://{addr}/ws").into_client_request().unwrap();
    req.headers_mut().insert(
        "sec-websocket-protocol",
        format!("jobs-v2, session.{token}").parse().unwrap(),
    );
    tokio_tungstenite::connect_async(req).await.unwrap().0
}

async fn connect(addr: SocketAddr) -> Ws {
    connect_as(addr, &member(addr).await).await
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
    let http = client(&member(s.addr).await);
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
    let devices = s.rt.frames.devices();
    assert_eq!(devices.len(), 1);
    assert!(devices[0].ends_with(":cam-1"));
    assert_eq!(s.rt.frames.latest(&devices[0]).unwrap().jpeg.len(), 4);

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

#[tokio::test]
async fn accounts_unique_normalized_and_private() {
    let s = start().await;
    let url = format!("http://{}/api", s.addr);
    // 未登入可載入入口。會員驗證失敗不能觸發瀏覽器自己的帳密視窗。
    let home = reqwest::get(format!("http://{}/", s.addr)).await.unwrap();
    assert_eq!(home.status(), 200);
    assert!(!home.headers().contains_key("www-authenticate"));
    for path in ["ui", "auth/session"] {
        let denied = reqwest::get(format!("{url}/{path}")).await.unwrap();
        assert_eq!(denied.status(), 401);
        assert!(!denied.headers().contains_key("www-authenticate"));
        let body: Value = denied.json().await.unwrap();
        assert_eq!(body["type"], "error");
    }
    assert!(
        tokio_tungstenite::connect_async(format!("ws://{}/ws", s.addr))
            .await
            .is_err()
    );
    for (field, bad) in [
        ("age", json!(0)),
        ("age", json!(121)),
        ("phone", json!("+8861")),
        ("username", json!("+1234")),
        ("email", json!("no-domain")),
        ("confirm_password", json!("oops")),
    ] {
        let mut data = registration();
        data[field] = bad;
        auth(s.addr, data, 400).await;
    }
    let a = member(s.addr).await;
    let mut other = registration();
    other["username"] = json!("Second");
    other["email"] = json!("second@example.test");
    other["phone"] = json!("+14155552671");
    for (field, value) in [
        ("username", "tESter"),
        ("email", "DEV@EXAMPLE.TEST"),
        ("phone", "+886912345678"),
    ] {
        let mut duplicate = other.clone();
        duplicate[field] = json!(value);
        auth(s.addr, duplicate, 409).await;
    }
    auth(s.addr, other, 200).await;
    let b = sign_in(s.addr, "+14155552671", PASSWORD).await;
    let mut first = connect_as(s.addr, &a).await;
    let mut second = connect_as(s.addr, &b).await;
    for sock in [&mut first, &mut second] {
        let mut request = hello("shared", PROTOCOL_VERSION, false);
        request["capabilities"]["speaker"] = json!(true);
        send(sock, request).await;
    }
    let Some(ServerMessage::Welcome {
        session_id: first_id,
        ..
    }) = recv(&mut first).await
    else {
        panic!()
    };
    let Some(ServerMessage::Welcome {
        session_id: second_id,
        ..
    }) = recv(&mut second).await
    else {
        panic!()
    };
    assert_ne!(first_id, second_id);
    s.mock.push_text("你好！");
    send(&mut first, json!({"type":"user_text","text":"嗨"})).await;
    let audio_url = loop {
        if let ServerMessage::PlayAudio { url, .. } = recv(&mut first).await.unwrap() {
            break format!("http://{}{url}", s.addr);
        }
    };
    assert_eq!(
        client(&a).get(&audio_url).send().await.unwrap().status(),
        200
    );
    assert_eq!(
        client(&b).get(&audio_url).send().await.unwrap().status(),
        404
    );
    let session: Value = client(&a)
        .get(format!("{url}/auth/session"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(session, json!({"type":"session","username":"Tester"}));
    assert_eq!(
        client(&a)
            .post(format!("{url}/auth/logout"))
            .send()
            .await
            .unwrap()
            .status(),
        200
    );
    assert_eq!(
        client(&a)
            .get(format!("{url}/skills"))
            .send()
            .await
            .unwrap()
            .status(),
        401
    );
    assert_eq!(
        client(&b)
            .get(format!("{url}/skills"))
            .send()
            .await
            .unwrap()
            .status(),
        200
    );
}

#[tokio::test]
async fn reset_requires_matching_pair_and_revokes_all_sessions() {
    let s = start().await;
    let a = member(s.addr).await;
    let b = sign_in(s.addr, " DEV@example.test ", PASSWORD).await;
    let c = sign_in(s.addr, "+886912345678", PASSWORD).await;
    let mut ws = connect_as(s.addr, &b).await;
    send(&mut ws, hello("phone", PROTOCOL_VERSION, false)).await;
    assert!(matches!(
        recv(&mut ws).await,
        Some(ServerMessage::Welcome { .. })
    ));
    let new_pass = "Example-New-Password-28";
    let mut reset = json!({"type":"reset_password","username":"TESTER","email":"wrong@example.test","password":new_pass,"confirm_password":new_pass});
    auth(s.addr, reset.clone(), 400).await;
    reset["email"] = json!("dev@example.test");
    auth(s.addr, reset, 200).await;
    for token in [&a, &b, &c] {
        let status = client(token)
            .get(format!("http://{}/api/auth/session", s.addr))
            .send()
            .await
            .unwrap()
            .status();
        assert_eq!(status, 401);
    }
    assert!(
        matches!(recv(&mut ws).await,Some(ServerMessage::Error{code,..}) if code=="session_expired")
    );
    assert!(recv(&mut ws).await.is_none());
    auth(
        s.addr,
        json!({"type":"login","identifier":"tester","password":PASSWORD}),
        401,
    )
    .await;
    sign_in(s.addr, "tester", new_pass).await;
    let db = rusqlite::Connection::open(s._tmp.path().join("data/accounts.sqlite3")).unwrap();
    let hash: String = db
        .query_row("SELECT password_hash FROM accounts", [], |r| r.get(0))
        .unwrap();
    assert!(hash.starts_with("$argon2id$"));
    assert!(!hash.contains(new_pass));
}

#[tokio::test]
async fn settings_are_private_and_apply_on_the_next_turn() {
    let s = start().await;
    let url = format!("http://{}/api/settings", s.addr);
    assert_eq!(reqwest::get(&url).await.unwrap().status(), 401);
    let first = member(s.addr).await;
    let mut ws = connect_as(s.addr, &first).await;
    send(&mut ws, hello("settings", PROTOCOL_VERSION, false)).await;
    recv(&mut ws).await;
    // 同一會員在另一台裝置修改設定，已經連線的裝置也應該套用。
    let http = client(&sign_in(s.addr, "Tester", PASSWORD).await);
    let update = |body: Value| http.put(&url).json(&body);
    let defaults: Value = http.get(&url).send().await.unwrap().json().await.unwrap();
    assert_eq!(defaults["username"], "Tester");
    assert_eq!(defaults["system_prompt"], "");
    assert!(defaults.get("password_hash").is_none());
    for bad in [
        json!({"type":"set_prompt","system_prompt":"長".repeat(1201)}),
        json!({"type":"set_prompt","system_prompt":"test","account_id":"x"}),
        json!({"type":"save_service","provider":"google","note":"a".repeat(81)}),
        json!({"type":"save_service","provider":"unknown","note":""}),
    ] {
        assert_eq!(update(bad).send().await.unwrap().status(), 400);
    }
    let preference = "請用三行短句回覆測試";
    let res = update(json!({"type":"set_prompt","system_prompt":preference}))
        .send()
        .await
        .unwrap();
    assert_eq!(res.status(), 200);
    assert_eq!(res.headers()["cache-control"], "no-store");
    for note in ["舊備註", "音樂專用"] {
        let data: Value =
            update(json!({"type":"save_service","provider":"apple_music","note":note}))
                .send()
                .await
                .unwrap()
                .json()
                .await
                .unwrap();
        assert_eq!(
            data["services"],
            json!([{"provider":"apple_music","note":note}])
        );
        assert_eq!(data["system_prompt"], preference);
    }
    let mut other = registration();
    other["username"] = json!("OtherUser");
    other["email"] = json!("other@example.test");
    other["phone"] = json!("+14155552671");
    auth(s.addr, other, 200).await;
    let second = sign_in(s.addr, "OtherUser", PASSWORD).await;
    let data: Value = client(&second)
        .get(&url)
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(data["system_prompt"], "");
    assert_eq!(data["services"], json!([]));
    for n in 0..2 {
        if n == 1 {
            let removed: Value = update(json!({"type":"remove_service","provider":"apple_music"}))
                .send()
                .await
                .unwrap()
                .json()
                .await
                .unwrap();
            assert_eq!(removed["services"], json!([]));
            let reset: Value = update(json!({"type":"set_prompt","system_prompt":"  "}))
                .send()
                .await
                .unwrap()
                .json()
                .await
                .unwrap();
            assert_eq!(reset, defaults);
        }
        s.mock.push_text("收到");
        send(&mut ws, json!({"type":"user_text","text":"跟我說個故事"})).await;
        wait_phase(&mut ws, Phase::Responding).await;
        let requests = s.mock.requests();
        let system = requests[n].messages[0].content.as_deref().unwrap();
        assert_eq!(system.contains(preference), n == 0);
        assert!(!system.contains("音樂專用"));
    }
}

#[tokio::test]
async fn wake_word_and_three_private_voice_slots() {
    let s = start().await;
    let url = format!("http://{}/api/wake", s.addr);
    assert_eq!(reqwest::get(&url).await.unwrap().status(), 401);
    let first = member(s.addr).await;
    let http = client(&first);
    let send = |revision: u32, action: Value| {
        http.post(&url)
            .json(&json!({"revision":revision, "action":action}))
    };
    let defaults: Value = http.get(&url).send().await.unwrap().json().await.unwrap();
    assert_eq!(
        defaults,
        json!({"revision":0,"keyword":"賈維斯","prints":[]})
    );
    let any = json!({"type":"verify","keyword":"賈維斯"});
    let reply: Value = send(0, any.clone())
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(reply["matched"], true);
    for bad in [
        json!({"type":"set_keyword","keyword":"!"}),
        json!({"type":"enroll","slot":1,"name":"A","embedding":vec![0;192]}),
        json!({"type":"enroll","slot":1,"name":"A","embedding":[1]}),
        json!({"type":"enroll","slot":4,"name":"A","embedding":vec![1;192]}),
        json!({"type":"enroll","slot":0,"name":"A","embedding":vec![1;192]}),
        json!({"type":"rename","slot":1,"name":"A"}),
        json!({"type":"verify","keyword":"賈維斯","account_id":"x"}),
    ] {
        assert_eq!(send(0, bad).send().await.unwrap().status(), 400);
    }
    let vector = |i: usize| {
        let mut v = vec![0.; 192];
        v[i] = 2.;
        v
    };
    let enroll = |i: usize, slot: u32| json!({"type":"enroll","slot":slot,"name":format!("聲紋{slot}"),"embedding":vector(i)});
    for slot in 1..=3 {
        let r = send(slot - 1, enroll(slot as usize, slot))
            .send()
            .await
            .unwrap();
        assert_eq!(r.headers()["cache-control"], "no-store");
        let data: Value = r.json().await.unwrap();
        assert_eq!(data["prints"].as_array().unwrap().len(), slot as usize);
        assert_eq!(data["prints"][0], json!({"slot":1,"name":"聲紋1"}));
        assert!(!data.to_string().contains("vector"));
    }
    assert_eq!(send(0, any.clone()).send().await.unwrap().status(), 409);
    let check = |i: usize| json!({"type":"verify","keyword":"賈維斯","embedding":vector(i)});
    for (action, ok) in [(any, false), (check(3), true), (check(0), false)] {
        let d: Value = send(3, action).send().await.unwrap().json().await.unwrap();
        assert_eq!(d["matched"], ok);
    }
    let mut other = registration();
    other["username"] = json!("SecondUser");
    other["phone"] = json!("+14155552671");
    other["email"] = json!("second@example.test");
    auth(s.addr, other, 200).await;
    let second = client(&sign_in(s.addr, "SecondUser", PASSWORD).await);
    let unchanged: Value = second.get(&url).send().await.unwrap().json().await.unwrap();
    assert_eq!(unchanged, defaults);
    assert_eq!(send(3, enroll(0, 3)).send().await.unwrap().status(), 200);
    for (i, ok) in [(0, true), (3, false)] {
        let d: Value = send(4, check(i))
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        assert_eq!(d["matched"], ok);
    }
    let renamed: Value = send(4, json!({"type":"rename","slot":3,"name":"客廳"}))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(renamed["prints"][2]["name"], "客廳");
    for slot in 1..=3 {
        assert_eq!(
            send(4 + slot, json!({"type":"remove","slot":slot}))
                .send()
                .await
                .unwrap()
                .status(),
            200
        );
    }
    assert_eq!(
        send(8, json!({"type":"set_keyword","keyword":"小助手"}))
            .send()
            .await
            .unwrap()
            .status(),
        200
    );
    for (word, ok) in [("賈維斯", false), ("小助手", true)] {
        let d: Value = send(9, json!({"type":"verify","keyword":word}))
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        assert_eq!(d["matched"], ok);
        assert_eq!(d["prints"], json!([]));
    }
}
