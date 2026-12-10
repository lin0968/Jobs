//! Conversation 狀態機測試（MockProvider，不需網路）。

use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Duration;

use async_trait::async_trait;
use jobs_core::protocol::{
    Base, Capabilities, Card, ErrorAction, Phase, Presentation, QuickDoneIcon, ServerMessage,
    UiAction, UiSnapshot,
};
use jobs_core::{
    presentation_for, AudioClip, BuiltinsPlugin, Conversation, ConversationConfig, MockProvider,
    Runtime, RuntimeBuilder, Tool, ToolContext, ToolMeta, ToolOutput, ToolProgress, ToolSpec,
};
use serde_json::{json, Value};
use tokio::sync::broadcast::Receiver;

fn spec(name: &str, desc: &str) -> ToolSpec {
    ToolSpec {
        name: name.into(),
        description: desc.into(),
        parameters: json!({"type": "object", "properties": {}}),
    }
}

/// 回傳快速完成卡。
struct AlarmTool(ToolSpec);
#[async_trait]
impl Tool for AlarmTool {
    fn spec(&self) -> &ToolSpec {
        &self.0
    }
    async fn call(&self, _args: Value, _ctx: ToolContext) -> ToolOutput {
        ToolOutput::success("鬧鐘已設定 07:00").with_card(Card::QuickDone {
            title: "鬧鐘已設定".into(),
            value: "07:00".into(),
            caption: Some("明天早上".into()),
            icon: QuickDoneIcon::Alarm,
        })
    }
}

/// 需要確認的工具，記錄執行次數。
struct AcOffTool(ToolSpec, Arc<AtomicUsize>);
#[async_trait]
impl Tool for AcOffTool {
    fn spec(&self) -> &ToolSpec {
        &self.0
    }
    fn meta(&self) -> ToolMeta {
        ToolMeta {
            confirm: true,
            confirm_template: Some("確定要關閉{room}冷氣嗎？".into()),
            ..Default::default()
        }
    }
    async fn call(&self, _args: Value, _ctx: ToolContext) -> ToolOutput {
        self.1.fetch_add(1, Ordering::SeqCst);
        ToolOutput::success("已送出")
    }
}

/// 長時間工具：回報進度。
struct ReportTool(ToolSpec);
#[async_trait]
impl Tool for ReportTool {
    fn spec(&self) -> &ToolSpec {
        &self.0
    }
    fn meta(&self) -> ToolMeta {
        ToolMeta {
            long_running: true,
            ..Default::default()
        }
    }
    async fn call(&self, _args: Value, ctx: ToolContext) -> ToolOutput {
        tokio::time::sleep(Duration::from_millis(50)).await;
        ctx.report(ToolProgress {
            progress: Some(0.5),
            step: Some("撰寫中".into()),
        });
        tokio::select! {
            _ = tokio::time::sleep(Duration::from_millis(300)) => {}
            _ = ctx.cancel.cancelled() => return ToolOutput::cancelled(),
        }
        ToolOutput::success("報告完成").with_card(Card::Info {
            title: "報告".into(),
            body: "完成".into(),
            items: None,
            summary: None,
        })
    }
}

/// 第一次失敗、之後成功。
struct FlakyTool(ToolSpec, Arc<AtomicUsize>);
#[async_trait]
impl Tool for FlakyTool {
    fn spec(&self) -> &ToolSpec {
        &self.0
    }
    async fn call(&self, _args: Value, _ctx: ToolContext) -> ToolOutput {
        if self.1.fetch_add(1, Ordering::SeqCst) == 0 {
            ToolOutput::failure("無法連線到氣象服務", true)
        } else {
            ToolOutput::success("ok").with_card(Card::Speech {
                text: "晴天".into(),
            })
        }
    }
}

fn fast_config() -> ConversationConfig {
    ConversationConfig {
        follow_up_timeout: Duration::from_millis(400),
        listen_timeout: Duration::from_secs(5),
        confirm_timeout: Duration::from_millis(500),
        error_timeout: Duration::from_secs(5),
        no_speaker_delay: Duration::from_millis(100),
        keep_card_in_follow_up: false,
        ..Default::default()
    }
}

struct Fixture {
    mock: Arc<MockProvider>,
    conv: Conversation,
    rx: Receiver<ServerMessage>,
    rt: Arc<Runtime>,
    ac_calls: Arc<AtomicUsize>,
}

fn fixture(caps: Capabilities) -> Fixture {
    fixture_with(caps, fast_config())
}

fn fixture_with(caps: Capabilities, cfg: ConversationConfig) -> Fixture {
    let mock = Arc::new(MockProvider::new());
    let ac_calls = Arc::new(AtomicUsize::new(0));
    let mut b = RuntimeBuilder::new();
    b.set_llm(mock.clone())
        .set_speech(Some(mock.clone()))
        .set_conversation_config(cfg)
        .add_tool(Arc::new(AlarmTool(spec("alarm_set", "設定鬧鐘"))))
        .add_tool(Arc::new(AcOffTool(
            spec("ac_off", "關閉冷氣"),
            ac_calls.clone(),
        )))
        .add_tool(Arc::new(ReportTool(spec(
            "report_write",
            "撰寫報告，需要幾分鐘",
        ))))
        .add_tool(Arc::new(FlakyTool(
            spec("weather_get", "查天氣"),
            Arc::new(AtomicUsize::new(0)),
        )));
    b.plugin(&BuiltinsPlugin).unwrap();
    let rt = b.build().unwrap();
    let conv = Conversation::new(rt.clone(), "dev-1");
    conv.set_capabilities(caps);
    let rx = conv.subscribe();
    Fixture {
        mock,
        conv,
        rx,
        rt,
        ac_calls,
    }
}

fn caps(mic: bool, speaker: bool) -> Capabilities {
    Capabilities {
        mic,
        camera: false,
        speaker,
        touch: true,
    }
}

async fn next_msg(rx: &mut Receiver<ServerMessage>) -> ServerMessage {
    tokio::time::timeout(Duration::from_secs(5), rx.recv())
        .await
        .expect("等待訊息逾時")
        .expect("channel 關閉")
}

/// 等到某個 phase 的畫面（略過中間訊息）。
async fn wait_phase(rx: &mut Receiver<ServerMessage>, phase: Phase) -> UiSnapshot {
    loop {
        if let ServerMessage::Ui { ui } = next_msg(rx).await {
            if ui.conversation.phase == phase {
                return ui;
            }
        }
    }
}

#[test]
fn presentation_rules() {
    let app = Base::App {
        app_id: "camera".into(),
    };
    let info = Card::Info {
        title: "t".into(),
        body: "b".into(),
        items: None,
        summary: None,
    };
    let speech = Card::Speech { text: "x".into() };
    assert_eq!(
        presentation_for(&Base::Standby, Phase::Idle, None),
        Presentation::Hidden
    );
    assert_eq!(
        presentation_for(&Base::Standby, Phase::Listening, None),
        Presentation::Expanded
    );
    // 主畫面用浮動小卡，方塊才不會被蓋住
    assert_eq!(
        presentation_for(&Base::Home, Phase::FollowUp, None),
        Presentation::Compact
    );
    assert_eq!(
        presentation_for(&app, Phase::Listening, None),
        Presentation::Compact
    );
    assert_eq!(
        presentation_for(&app, Phase::Responding, Some(&speech)),
        Presentation::Compact
    );
    assert_eq!(
        presentation_for(&app, Phase::Responding, Some(&info)),
        Presentation::Expanded
    );
    assert_eq!(
        presentation_for(&app, Phase::Confirming, None),
        Presentation::Expanded
    );
}

#[tokio::test]
async fn wake_listens_and_opens_mic() {
    let mut f = fixture(caps(true, false));
    f.conv.wake();
    match next_msg(&mut f.rx).await {
        ServerMessage::Ui { ui } => {
            assert_eq!(ui.conversation.phase, Phase::Listening);
            assert_eq!(ui.conversation.presentation, Presentation::Expanded);
        }
        other => panic!("預期 ui，收到 {other:?}"),
    }
    assert!(matches!(
        next_msg(&mut f.rx).await,
        ServerMessage::Capture { mic: true, .. }
    ));
    f.conv.ui_action(UiAction::Cancel, None, None);
    let ui = wait_phase(&mut f.rx, Phase::Idle).await;
    assert_eq!(ui.conversation.presentation, Presentation::Hidden);
    assert!(matches!(
        next_msg(&mut f.rx).await,
        ServerMessage::Capture { mic: false, .. }
    ));
}

#[tokio::test]
async fn text_turn_full_cycle() {
    let mut f = fixture(caps(false, false));
    f.mock.push_text("明天會下雨，記得帶傘。");
    f.conv.user_text("明天天氣如何");
    let ui = wait_phase(&mut f.rx, Phase::Thinking).await;
    assert_eq!(ui.conversation.transcript.as_deref(), Some("明天天氣如何"));
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(
        ui.conversation.card,
        Some(Card::Speech {
            text: "明天會下雨，記得帶傘。".into()
        })
    );
    assert!(ui.status.model_online);
    wait_phase(&mut f.rx, Phase::FollowUp).await;
    wait_phase(&mut f.rx, Phase::Idle).await;
    // 系統提示 + 使用者訊息，並附上工具
    let req = &f.mock.requests()[0];
    assert_eq!(req.messages[0].role, "system");
    assert!(req.tools.iter().any(|t| t.name == "ui_navigate"));
}

#[tokio::test]
async fn router_navigates_without_llm() {
    let mut f = fixture(caps(false, false));
    f.conv.user_text("打開雲監視器");
    let ui = wait_phase(&mut f.rx, Phase::Idle).await;
    assert_eq!(
        ui.base,
        Base::App {
            app_id: "camera".into()
        }
    );
    assert!(f.mock.requests().is_empty());
}

#[tokio::test]
async fn tool_card_shown_verbatim_compact_in_app() {
    let mut f = fixture(caps(false, false));
    f.conv
        .ui_action(UiAction::OpenApp, None, Some("docs".into()));
    f.mock.push_tool_call("alarm_set", json!({"time": "07:00"}));
    f.conv.user_text("明天早上七點叫我");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert!(
        matches!(ui.conversation.card, Some(Card::QuickDone { ref value, .. }) if value == "07:00")
    );
    assert_eq!(ui.conversation.presentation, Presentation::Compact);
    // 卡片後不再呼叫模型
    assert_eq!(f.mock.requests().len(), 1);
}

#[tokio::test]
async fn confirm_then_execute() {
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("ac_off", json!({"room": "客廳"}));
    f.mock.push_text("已送出關閉客廳冷氣的指令。");
    f.conv.user_text("關掉客廳冷氣");
    let ui = wait_phase(&mut f.rx, Phase::Confirming).await;
    let Some(Card::Confirm {
        request_id,
        question,
        ..
    }) = ui.conversation.card
    else {
        panic!("預期確認卡");
    };
    assert_eq!(question, "確定要關閉客廳冷氣嗎？");
    assert_eq!(f.ac_calls.load(Ordering::SeqCst), 0);
    f.conv.ui_action(UiAction::Confirm, Some(request_id), None);
    wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(f.ac_calls.load(Ordering::SeqCst), 1);
}

#[tokio::test]
async fn reject_and_timeout_cancel() {
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("ac_off", json!({"room": "客廳"}));
    f.conv.user_text("關掉客廳冷氣");
    wait_phase(&mut f.rx, Phase::Confirming).await;
    f.conv.ui_action(UiAction::Reject, None, None);
    // 按取消要說一聲，不能默默消失
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert!(
        matches!(&ui.conversation.card, Some(Card::Speech { text }) if text.contains("不做了")),
        "{:?}",
        ui.conversation.card
    );
    assert_eq!(f.ac_calls.load(Ordering::SeqCst), 0);
    wait_phase(&mut f.rx, Phase::Idle).await;

    // 逾時＝取消
    f.mock.push_tool_call("ac_off", json!({"room": "臥室"}));
    f.conv.user_text("關掉臥室冷氣");
    wait_phase(&mut f.rx, Phase::Confirming).await;
    wait_phase(&mut f.rx, Phase::Idle).await;

    // 斷線＝取消
    f.mock.push_tool_call("ac_off", json!({"room": "書房"}));
    f.conv.user_text("關掉書房冷氣");
    wait_phase(&mut f.rx, Phase::Confirming).await;
    f.conv.disconnected();
    wait_phase(&mut f.rx, Phase::Idle).await;
    assert_eq!(f.ac_calls.load(Ordering::SeqCst), 0);
}

#[tokio::test]
async fn long_running_progress() {
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("report_write", json!({}));
    f.conv.user_text("幫我寫一份報告");
    let ui = wait_phase(&mut f.rx, Phase::Working).await;
    assert!(
        matches!(ui.conversation.card, Some(Card::Working { progress: None, ref title, .. }) if title == "撰寫報告")
    );
    let ui = wait_phase(&mut f.rx, Phase::Working).await;
    assert!(
        matches!(ui.conversation.card, Some(Card::Working { progress: Some(p), ref step, .. }) if p == 0.5 && step == "撰寫中")
    );
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert!(matches!(ui.conversation.card, Some(Card::Info { .. })));
}

#[tokio::test]
async fn failure_shows_error_and_retry_reruns() {
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("weather_get", json!({}));
    f.mock.push_text("抱歉，查不到天氣。");
    f.conv.user_text("今天天氣");
    let ui = wait_phase(&mut f.rx, Phase::Error).await;
    let Some(Card::Error {
        request_id,
        reason,
        actions,
        ..
    }) = ui.conversation.card
    else {
        panic!("預期失敗卡");
    };
    assert_eq!(reason, "無法連線到氣象服務");
    assert_eq!(actions, vec![ErrorAction::Retry, ErrorAction::Cancel]);
    f.mock.push_tool_call("weather_get", json!({}));
    f.conv.ui_action(UiAction::Retry, request_id, None);
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(
        ui.conversation.card,
        Some(Card::Speech {
            text: "晴天".into()
        })
    );
}

#[tokio::test]
async fn llm_error_marks_model_offline() {
    let mut f = fixture(caps(false, false));
    f.mock.push_error("connection refused");
    f.conv.user_text("你好");
    let ui = wait_phase(&mut f.rx, Phase::Error).await;
    assert!(!ui.status.model_online);
    assert!(!f.rt.status().model_online);
}

#[tokio::test]
async fn tts_then_playback_done() {
    let mut f = fixture(caps(true, true));
    f.mock.push_text("你好！");
    f.conv.user_text("嗨");
    wait_phase(&mut f.rx, Phase::Responding).await;
    let (id, url) = loop {
        if let ServerMessage::PlayAudio {
            utterance_id,
            url,
            text,
        } = next_msg(&mut f.rx).await
        {
            assert_eq!(text, "你好！");
            break (utterance_id, url);
        }
    };
    assert_eq!(url, format!("/api/tts/{id}"));
    assert!(f.rt.tts_cache.get(&id).is_some());
    f.conv.playback_done(&id);
    wait_phase(&mut f.rx, Phase::FollowUp).await;
    assert!(matches!(
        next_msg(&mut f.rx).await,
        ServerMessage::Capture { mic: true, .. }
    ));
}

#[tokio::test]
async fn follow_up_keeps_result_card() {
    let cfg = ConversationConfig {
        keep_card_in_follow_up: true,
        follow_up_timeout: Duration::from_millis(400),
        ..fast_config()
    };
    let mut f = fixture_with(caps(true, true), cfg);
    f.mock.push_text("好");
    f.conv.user_text("嗨");
    wait_phase(&mut f.rx, Phase::Responding).await;
    let id = loop {
        if let ServerMessage::PlayAudio { utterance_id, .. } = next_msg(&mut f.rx).await {
            break utterance_id;
        }
    };
    // 語音播完：進入 follow_up（可以接著說），卡片一直留著，直到追問結束回到 idle
    f.conv.playback_done(&id);
    let ui = wait_phase(&mut f.rx, Phase::FollowUp).await;
    assert!(ui.conversation.card.is_some());
    let next = loop {
        if let ServerMessage::Ui { ui } = next_msg(&mut f.rx).await {
            break ui;
        }
    };
    assert_eq!(next.conversation.phase, Phase::Idle);
}

#[tokio::test]
async fn tts_failure_skips_audio() {
    let mut f = fixture(caps(false, true));
    f.mock.set_tts_fail(true);
    f.conv.user_text("嗨");
    wait_phase(&mut f.rx, Phase::Responding).await;
    loop {
        match next_msg(&mut f.rx).await {
            ServerMessage::PlayAudio { .. } => panic!("TTS 失敗時不應播放"),
            ServerMessage::Ui { ui } if ui.conversation.phase == Phase::FollowUp => break,
            _ => {}
        }
    }
}

#[tokio::test]
async fn audio_after_cancel_is_dropped() {
    let mut f = fixture(caps(true, false));
    f.conv.wake();
    wait_phase(&mut f.rx, Phase::Listening).await;
    // 收音中按「停止」：麥克風關閉後才送到的最後一段不可以變成一句話
    f.conv.cancel();
    wait_phase(&mut f.rx, Phase::Idle).await;
    f.conv.audio(AudioClip {
        pcm: vec![0; 3200],
        sample_rate: 16000,
        channels: 1,
    });
    tokio::time::sleep(Duration::from_millis(200)).await;
    while let Ok(msg) = f.rx.try_recv() {
        if let ServerMessage::Ui { ui } = msg {
            assert_eq!(ui.conversation.phase, Phase::Idle);
        }
    }
}

#[tokio::test]
async fn audio_goes_through_stt() {
    let mut f = fixture(caps(true, false));
    f.mock.set_transcript("打開智慧管家");
    f.conv.wake();
    wait_phase(&mut f.rx, Phase::Listening).await;
    f.conv.audio(AudioClip {
        pcm: vec![0; 3200],
        sample_rate: 16000,
        channels: 1,
    });
    let ui = wait_phase(&mut f.rx, Phase::Thinking).await;
    assert_eq!(ui.conversation.transcript, None);
    let ui = wait_phase(&mut f.rx, Phase::Idle).await;
    assert_eq!(
        ui.base,
        Base::App {
            app_id: "home_butler".into()
        }
    );
}

#[tokio::test]
async fn partial_failure_goes_back_to_model() {
    // 一句話兩件事：鬧鐘成功、天氣失敗 → 不可只顯示鬧鐘卡而把失敗吞掉，要交回模型說明
    let mut f = fixture(caps(false, false));
    f.mock.push(jobs_core::providers::MockReply::Message(
        jobs_core::ChatMessage::assistant_tool_calls(
            None,
            vec![
                jobs_core::ToolCall::new("c1", "alarm_set", json!({})),
                jobs_core::ToolCall::new("c2", "weather_get", json!({})),
            ],
        ),
    ));
    f.mock.push_text("鬧鐘設好了，但天氣暫時查不到。");
    f.conv.user_text("設鬧鐘然後查天氣");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(
        ui.conversation.card,
        Some(Card::Speech {
            text: "鬧鐘設好了，但天氣暫時查不到。".into()
        })
    );
}

#[tokio::test]
async fn single_card_still_ends_early() {
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("alarm_set", json!({}));
    f.conv.user_text("設鬧鐘");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert!(matches!(ui.conversation.card, Some(Card::QuickDone { .. })));
}

#[tokio::test]
async fn claim_without_tool_is_retried_then_replaced() {
    // 模型沒呼叫工具卻說「已關閉」→ 提醒一次；改用工具就正常出卡
    let mut f = fixture(caps(false, false));
    f.mock.push_text("設備已確認：臥室燈 現在 關閉。");
    f.mock.push_tool_call("alarm_set", json!({}));
    f.conv.user_text("設鬧鐘");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert!(matches!(ui.conversation.card, Some(Card::QuickDone { .. })));

    // 再犯一次 → 換成誠實的道歉
    let mut f = fixture(caps(false, false));
    f.mock.push_text("好，已關閉。");
    f.mock.push_text("已經關閉了。");
    f.conv.user_text("關燈");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    let Some(Card::Speech { text }) = ui.conversation.card else {
        panic!("預期文字回答");
    };
    assert!(text.contains("沒有處理好"), "{text}");
}

#[tokio::test]
async fn non_retryable_failure_shows_model_question() {
    // 不能重試的失敗（例如要使用者說清楚）→ 顯示模型的反問，不顯示「任務失敗」
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("no_such_tool", json!({}));
    f.mock.push_text("要關哪個房間的燈呢？");
    f.conv.user_text("關燈");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(
        ui.conversation.card,
        Some(Card::Speech {
            text: "要關哪個房間的燈呢？".into()
        })
    );
}

#[tokio::test]
async fn go_home_ends_follow_up() {
    // 追問中使用者自己點「應用程式」→ 結束追問、回到首頁，不再被「我在這裡」蓋住
    let mut f = fixture(caps(true, true));
    f.mock.push_text("你好！");
    f.conv.user_text("嗨");
    wait_phase(&mut f.rx, Phase::Responding).await;
    let id = loop {
        if let ServerMessage::PlayAudio { utterance_id, .. } = next_msg(&mut f.rx).await {
            break utterance_id;
        }
    };
    f.conv.playback_done(&id);
    wait_phase(&mut f.rx, Phase::FollowUp).await;
    f.conv.ui_action(UiAction::GoHome, None, None);
    wait_phase(&mut f.rx, Phase::Idle).await;
    let ui = loop {
        if let ServerMessage::Ui { ui } = next_msg(&mut f.rx).await {
            if ui.base == Base::Home {
                break ui;
            }
        }
    };
    assert_eq!(ui.conversation.phase, Phase::Idle);
}

#[tokio::test]
async fn history_keeps_tool_calls() {
    // 下一輪的上下文要看得到上一輪的工具呼叫與結果（模型才學到「事實是查來的」）
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("alarm_set", json!({}));
    f.conv.user_text("設鬧鐘");
    wait_phase(&mut f.rx, Phase::Responding).await;
    f.mock.push_text("好的。");
    f.conv.user_text("謝謝");
    wait_phase(&mut f.rx, Phase::Responding).await;
    let reqs = f.mock.requests();
    let last = reqs.last().expect("有請求");
    let roles: Vec<&str> = last.messages.iter().map(|m| m.role.as_str()).collect();
    assert_eq!(
        roles,
        ["system", "user", "assistant", "tool", "assistant", "user"]
    );
    assert!(last.messages[2].tool_calls.is_some());
    assert_eq!(
        last.messages[4].content.as_deref(),
        Some("鬧鐘已設定，明天早上 07:00")
    );
}

#[tokio::test]
async fn dismissal_acknowledges_and_keeps_listening() {
    // 「不用」：回一句短話，接著等追問（使用者可以把後半句要求講完）
    let mut f = fixture(caps(true, false));
    f.conv.wake();
    wait_phase(&mut f.rx, Phase::Listening).await;
    f.mock.set_transcript("不用");
    f.conv.audio(AudioClip {
        pcm: vec![0; 3200],
        sample_rate: 16000,
        channels: 1,
    });
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(
        ui.conversation.card,
        Some(Card::Speech {
            text: "好的，有需要再叫我。".into()
        })
    );
    wait_phase(&mut f.rx, Phase::FollowUp).await;
}

#[tokio::test]
async fn multiple_cards_answer_from_tool_results() {
    // 一句話做兩件事都成功：回答直接用工具回報的結果，不讓模型重寫數字
    let mut f = fixture(caps(false, false));
    f.mock.push(jobs_core::providers::MockReply::Message(
        jobs_core::ChatMessage::assistant_tool_calls(
            None,
            vec![
                jobs_core::ToolCall::new("c1", "alarm_set", json!({})),
                jobs_core::ToolCall::new("c2", "alarm_set", json!({})),
            ],
        ),
    ));
    f.mock.push_text("鬧鐘設在 9 點。");
    f.conv.user_text("設兩個鬧鐘");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    // 結果一件一列的清單卡，不採用模型自己寫的數字
    let Some(Card::Info {
        title,
        items,
        summary,
        ..
    }) = ui.conversation.card
    else {
        panic!("預期清單卡");
    };
    assert_eq!(title, "完成 2 件事");
    assert_eq!(items.map(|i| i.len()), Some(2));
    assert!(!summary.unwrap_or_default().contains("9 點"));
}

#[tokio::test]
async fn recalls_done_actions_without_fallback() {
    // 問「剛剛做了什麼」：依記憶回答「已設定鬧鐘」是正確的，不可換成「沒有真的做到」
    let mut f = fixture(caps(false, false));
    f.mock.push_tool_call("alarm_set", json!({}));
    f.conv.user_text("設鬧鐘");
    wait_phase(&mut f.rx, Phase::Responding).await;
    f.mock.push_text("剛剛已設定一個鬧鐘。");
    f.conv.user_text("你剛剛幫我做了哪些事");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    let Some(Card::Speech { text }) = ui.conversation.card else {
        panic!("預期文字回答");
    };
    assert!(text.contains("已設定"), "{text}");
}

#[tokio::test]
async fn partial_success_is_reported_when_model_omits_it() {
    // 鬧鐘成功、天氣失敗，模型只講天氣：成功的那件要補在前面，不然使用者以為都沒做
    let mut f = fixture(caps(false, false));
    f.mock.push(jobs_core::providers::MockReply::Message(
        jobs_core::ChatMessage::assistant_tool_calls(
            None,
            vec![
                jobs_core::ToolCall::new("c1", "alarm_set", json!({})),
                jobs_core::ToolCall::new("c2", "weather_get", json!({})),
            ],
        ),
    ));
    f.mock.push_text("天氣暫時查不到。");
    f.conv.user_text("設鬧鐘、查天氣");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    let Some(Card::Speech { text }) = ui.conversation.card else {
        panic!("預期文字回答");
    };
    assert!(text.starts_with("鬧鐘已設定"), "{text}");
    assert!(text.ends_with("天氣暫時查不到。"), "{text}");
}

#[tokio::test]
async fn tap_then_unheard_says_so() {
    // 點螢幕說話但辨識不到內容：要說「沒聽清楚」，不可以默默回到待機
    let mut f = fixture(caps(true, false));
    f.conv.wake();
    wait_phase(&mut f.rx, Phase::Listening).await;
    f.mock.set_transcript("");
    f.conv.audio(AudioClip {
        pcm: vec![0; 3200],
        sample_rate: 16000,
        channels: 1,
    });
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    let Some(Card::Speech { text }) = ui.conversation.card else {
        panic!("預期文字回答");
    };
    assert!(text.contains("沒聽清楚"), "{text}");
}

#[tokio::test(start_paused = true)]
async fn tap_then_silence_explains_on_screen() {
    // 點了螢幕卻一直沒出聲：逾時後要用文字說明，不可以默默回到時鐘
    let mut f = fixture(caps(true, false));
    f.conv.wake();
    wait_phase(&mut f.rx, Phase::Listening).await;
    // 收聽逾時（5 秒）和等待訊息的上限一樣長，先讓時間走一段
    tokio::time::sleep(Duration::from_secs(3)).await;
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    let Some(Card::Speech { text }) = ui.conversation.card else {
        panic!("預期文字說明");
    };
    assert!(text.contains("沒有聽到聲音"), "{text}");
    tokio::time::sleep(Duration::from_secs(12)).await;
    wait_phase(&mut f.rx, Phase::Idle).await;
}

#[tokio::test]
async fn confirm_by_voice_or_text() {
    // 確認卡顯示中：說「好」＝確定、說「先不要」＝拒絕，麥克風要開著；其他話不影響卡片
    let mut f = fixture(caps(true, false));
    f.mock.push_tool_call("ac_off", json!({"room": "客廳"}));
    f.conv.user_text("關掉客廳冷氣");
    wait_phase(&mut f.rx, Phase::Confirming).await;
    f.mock.set_transcript("好");
    f.conv.audio(AudioClip {
        pcm: vec![0; 3200],
        sample_rate: 16000,
        channels: 1,
    });
    wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(f.ac_calls.load(Ordering::SeqCst), 1);
    wait_phase(&mut f.rx, Phase::Idle).await;

    f.mock.push_tool_call("ac_off", json!({"room": "臥室"}));
    f.conv.user_text("關掉臥室冷氣");
    wait_phase(&mut f.rx, Phase::Confirming).await;
    // 問句：卡片留著，提示聽到了什麼
    f.conv.user_text("是哪一台？");
    let ui = wait_phase(&mut f.rx, Phase::Confirming).await;
    assert!(
        matches!(&ui.conversation.card, Some(Card::Confirm { detail: Some(d), .. }) if d.contains("是哪一台")),
        "{:?}",
        ui.conversation.card
    );
    f.conv.user_text("先不要");
    let ui = wait_phase(&mut f.rx, Phase::Responding).await;
    assert!(
        matches!(&ui.conversation.card, Some(Card::Speech { text }) if text.contains("不做了")),
        "{:?}",
        ui.conversation.card
    );
    assert_eq!(f.ac_calls.load(Ordering::SeqCst), 1);
}

#[tokio::test]
async fn interrupted_utterance_is_carried_over() {
    // 前一句還在思考就送出下一句：前一句要交給下一輪，不可以默默不見
    let mut f = fixture(caps(false, false));
    f.mock.set_delay(Duration::from_millis(300));
    f.mock.push_text("好").push_text("好");
    f.conv.user_text("全部的燈關掉");
    wait_phase(&mut f.rx, Phase::Thinking).await;
    f.conv.user_text("明天七點叫我");
    wait_phase(&mut f.rx, Phase::Responding).await;
    let last = f.mock.requests().pop().unwrap();
    assert!(
        last.messages.iter().any(|m| m
            .content
            .as_deref()
            .is_some_and(|c| c == "全部的燈關掉。明天七點叫我")),
        "{:?}",
        last.messages
    );
}

#[tokio::test]
async fn one_confirm_per_tool_per_turn() {
    // 「客廳跟臥室的冷氣都關掉」：同一句話呼叫兩次同一個需確認的工具，只要確認一次
    let mut f = fixture(caps(false, false));
    f.mock
        .push_tool_call("ac_off", json!({"room": "客廳"}))
        .push_tool_call("ac_off", json!({"room": "臥室"}));
    f.conv.user_text("客廳跟臥室的冷氣都關掉");
    wait_phase(&mut f.rx, Phase::Confirming).await;
    f.conv.ui_action(UiAction::Confirm, None, None);
    wait_phase(&mut f.rx, Phase::Responding).await;
    assert_eq!(f.ac_calls.load(Ordering::SeqCst), 2);
}
