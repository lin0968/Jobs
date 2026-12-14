//! 對話控制器：每個裝置一個，依 docs/protocol.md 產生 UiSnapshot 狀態轉換。
//!
//! ```text
//! idle ─wake→ listening ─語音/文字→ thinking ─路由器/agent loop→ responding ─播放完畢→ follow_up ─逾時→ idle
//!                                      │                ├ 需確認的工具 → confirming ─確認→ thinking/working
//!                                      │                ├ 長時間工具   → working（progress 事件更新）
//!                                      └────────────────┴ 失敗         → error ─retry→ thinking
//! ```
//!
//! 所有供應者都由 [`Runtime`] 注入，因此可以在沒有網路的情況下測試。

use std::sync::{Arc, Mutex, MutexGuard, Weak};
use std::time::Duration;

use async_trait::async_trait;
use jobs_protocol::{
    Base, Capabilities, Card, Conversation as ConversationView, ErrorAction, Phase, Presentation,
    ServerMessage, UiAction, UiSnapshot,
};
use serde_json::{json, Value};
use tokio::sync::{broadcast, mpsc, oneshot};
use tokio_util::sync::CancellationToken;

use crate::agent_loop::{LoopError, LoopInput, ToolExecutor};
use crate::llm::{ChatMessage, ToolCall};
use crate::router::{RouteAction, RouteContext, RouteOutcome};
use crate::runtime::Runtime;
use crate::session_log::LogEntry;
use crate::speech::AudioClip;
use crate::tools::{fill_template, ToolContext, ToolEffect, ToolOutput};

/// 一輪對話的輸入（失敗重試時原樣重跑）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TurnInput {
    Text(String),
    Audio(AudioClip),
}

/// 依 docs/protocol.md 計算對話層呈現方式。
pub fn presentation_for(base: &Base, phase: Phase, card: Option<&Card>) -> Presentation {
    if phase == Phase::Idle {
        return Presentation::Hidden;
    }
    match base {
        Base::Standby => Presentation::Expanded,
        // 主畫面和應用程式頁一樣用浮動小卡：換到主畫面後要看得到方塊（曾被展開的對話層蓋住約一分鐘）
        Base::Home | Base::App { .. } => {
            if phase == Phase::Confirming || matches!(card, Some(Card::Info { .. })) {
                Presentation::Expanded
            } else {
                Presentation::Compact
            }
        }
    }
}

struct TurnHandle {
    id: u64,
    cancel: CancellationToken,
}

struct PendingConfirm {
    request_id: String,
    tx: oneshot::Sender<bool>,
}

struct RetryInfo {
    request_id: String,
    input: TurnInput,
}

struct State {
    base: Base,
    phase: Phase,
    transcript: Option<String>,
    card: Option<Card>,
    caps: Capabilities,
    /// 每次 phase 轉換加 1；計時器據此判斷是否仍有效。
    epoch: u64,
    turn: Option<TurnHandle>,
    /// 還在思考就被下一句打斷的那句話：交給下一輪一起考慮，不要默默不見
    /// （接手的 turn id, 那句話）：只給接手的那一輪，被取消的舊一輪不可以拿走
    interrupted: Option<(u64, String)>,
    next_turn_id: u64,
    confirm: Option<PendingConfirm>,
    retry: Option<RetryInfo>,
    /// 等待 playback_done 的 utterance。
    utterance: Option<String>,
    /// 麥克風已被 agent 關閉：之後才送到的那段語音要丟棄。
    drop_next_audio: bool,
    /// 目前回覆卡片開始顯示的時間（最短顯示時間用）。
    card_shown_at: Option<std::time::Instant>,
    mic_on: bool,
    /// 對話記憶：一輪一筆（user → [assistant 工具呼叫 → tool 結果]… → assistant 回答）。
    history: std::collections::VecDeque<Vec<ChatMessage>>,
    /// 上一輪結束的時間：隔太久（`history_ttl`）就清空記憶，重新開始。
    last_turn_at: Option<std::time::Instant>,
    /// 這次收音是使用者點螢幕喚醒的（不是追問時自動開麥克風）：沒聽到內容要說一聲，不可以默默結束。
    woke_by_tap: bool,
    /// 這段對話裡完成的操作（「08:05 客廳燈已關閉」），回答「剛剛做了什麼」用；和記憶一起清空。
    actions: std::collections::VecDeque<String>,
}

struct Inner {
    rt: Arc<Runtime>,
    personal_prompt: tokio::sync::watch::Receiver<String>,
    device_id: String,
    session_id: String,
    tx: broadcast::Sender<ServerMessage>,
    state: Mutex<State>,
}

/// 確認卡的口頭回答：「確定／好／對」→ 同意，「不要／先不要／不用」→ 拒絕，其他（或太長的句子）→ 不算。
pub(crate) fn confirm_answer(text: &str) -> Option<bool> {
    // 問句（「是哪兩個鬧鐘？」）不是回答，絕對不能當成「是」
    const QUESTION: &[&str] = &["哪", "什麼", "嗎", "幾", "誰", "呢", "?", "？"];
    if QUESTION.iter().any(|w| text.contains(w)) {
        return None;
    }
    let t: String = text
        .chars()
        .filter(|c| {
            !c.is_whitespace() && !c.is_ascii_punctuation() && !"，。！？、～…".contains(*c)
        })
        .collect();
    if t.is_empty() || t.chars().count() > 8 {
        return None;
    }
    const NO: &[&str] = &[
        "不要",
        "不用",
        "不好",
        "不是",
        "不行",
        "取消",
        "算了",
        "等一下",
        "等等",
        "別",
    ];
    const YES: &[&str] = &[
        "確定",
        "確認",
        "好",
        "對",
        "是",
        "可以",
        "沒問題",
        "執行",
        "要",
        "OK",
        "ok",
    ];
    if NO.iter().any(|w| t.contains(w)) {
        return Some(false);
    }
    if YES.iter().any(|w| t.starts_with(w)) {
        return Some(true);
    }
    None
}

/// 對話控制器（可便宜地 clone，內部共用狀態）。
#[derive(Clone)]
pub struct Conversation {
    inner: Arc<Inner>,
}

impl Conversation {
    pub fn new(rt: Arc<Runtime>, device_id: impl Into<String>) -> Self {
        Self::with_prompt(rt, device_id, tokio::sync::watch::channel(String::new()).1)
    }

    /// 同一會員的不同裝置共用提示詞，每輪只讀取一次。
    pub fn with_prompt(
        rt: Arc<Runtime>,
        device_id: impl Into<String>,
        personal_prompt: tokio::sync::watch::Receiver<String>,
    ) -> Self {
        let (tx, _) = broadcast::channel(256);
        Self {
            inner: Arc::new(Inner {
                rt,
                personal_prompt,
                device_id: device_id.into(),
                session_id: uuid::Uuid::new_v4().to_string(),
                tx,
                state: Mutex::new(State {
                    base: Base::Standby,
                    phase: Phase::Idle,
                    transcript: None,
                    card: None,
                    caps: Capabilities::default(),
                    epoch: 0,
                    turn: None,
                    interrupted: None,
                    next_turn_id: 1,
                    confirm: None,
                    retry: None,
                    utterance: None,
                    drop_next_audio: false,
                    card_shown_at: None,
                    mic_on: false,
                    history: Default::default(),
                    last_turn_at: None,
                    actions: Default::default(),
                    woke_by_tap: false,
                }),
            }),
        }
    }

    pub fn device_id(&self) -> &str {
        &self.inner.device_id
    }

    pub fn session_id(&self) -> &str {
        &self.inner.session_id
    }

    pub fn runtime(&self) -> &Arc<Runtime> {
        &self.inner.rt
    }

    /// 訂閱要送給此裝置的訊息（ui、capture、play_audio、stop_audio）。
    pub fn subscribe(&self) -> broadcast::Receiver<ServerMessage> {
        self.inner.tx.subscribe()
    }

    /// 目前的畫面快照。
    pub fn snapshot(&self) -> UiSnapshot {
        let st = self.lock();
        self.inner.snapshot_of(&st)
    }

    /// 客戶端（重新）連線時設定能力。之後請呼叫 [`Self::sync_capture`]。
    pub fn set_capabilities(&self, caps: Capabilities) {
        let mut st = self.lock();
        st.caps = caps;
        st.mic_on = false;
    }

    /// 依目前狀態重新送出 capture（例如重新連線、送完 welcome 之後）。
    pub fn sync_capture(&self) {
        let mut st = self.lock();
        self.inner.sync_mic(&mut st);
    }

    /// 狀態列（例如 model_online）變更後重新推送畫面。
    pub fn refresh_status(&self) {
        let st = self.lock();
        self.inner.emit_ui(&st);
    }

    // ───────────── 輸入 ─────────────

    /// 喚醒：進入 listening 並開啟麥克風。
    pub fn wake(&self) {
        let mut st = self.lock();
        self.inner.cancel_turn(&mut st);
        self.inner.stop_audio(&mut st);
        st.retry = None;
        st.woke_by_tap = true;
        let e = self.inner.transition(&mut st, Phase::Listening, None, None);
        self.schedule(self.inner.rt.conversation.listen_timeout, e, Phase::Idle);
    }

    /// 文字輸入。
    pub fn user_text(&self, text: impl Into<String>) {
        let text = text.into();
        if text.trim().is_empty() {
            return;
        }
        // 確認卡顯示中打「確定」「先不要」：直接回答確認卡（不然新的一句會把確認取消掉）
        if self.answer_confirm(&text) {
            return;
        }
        self.start_turn(TurnInput::Text(text));
    }

    /// 確認卡顯示中的一句話：確認／拒絕，或認不出來時提示使用者；只要確認卡在，就回 true（這句話不再當成新的請求）。
    fn answer_confirm(&self, text: &str) -> bool {
        let mut st = self.lock();
        if st.phase != Phase::Confirming || st.confirm.is_none() {
            return false;
        }
        let Some(yes) = confirm_answer(text) else {
            // 聽到／打了別的話：卡片留著，但要讓使用者知道有收到、現在在等什麼
            let heard: String = text.trim().chars().take(12).collect();
            if let Some(Card::Confirm { detail, .. }) = st.card.as_mut() {
                *detail = Some(format!(
                    "聽到「{heard}」。請先回答這張卡片：說或按「確定」或「先不要」"
                ));
            }
            self.inner.emit_ui(&st);
            return true;
        };
        if let Some(c) = st.confirm.take() {
            let _ = c.tx.send(yes);
        }
        true
    }

    /// 一段語音（audio_end 時呼叫）。
    pub fn audio(&self, clip: AudioClip) {
        {
            // 收音中被取消（使用者按「停止」）：麥克風關閉後才送到的最後一段不可以再當成一句話送出
            let mut st = self.lock();
            if std::mem::take(&mut st.drop_next_audio) {
                tracing::debug!(device = %self.inner.device_id, "丟棄已取消的語音");
                return;
            }
        }
        if clip.pcm.is_empty() {
            let mut st = self.lock();
            if st.phase == Phase::Listening {
                self.go_idle(&mut st);
            }
            return;
        }
        // 確認卡顯示中說的話（抱著小孩、手不方便的人）：只辨識「確定／先不要」，其他的忽略，卡片留著
        let confirming = {
            let st = self.lock();
            st.phase == Phase::Confirming && st.confirm.is_some()
        };
        if confirming {
            let Some(speech) = self.inner.rt.speech.clone() else {
                return;
            };
            let conv = self.clone();
            tokio::spawn(async move {
                match speech.transcribe(&clip).await {
                    Ok(text) => {
                        if !conv.answer_confirm(&text) {
                            tracing::debug!(%text, "確認卡已經不在了，忽略");
                        }
                    }
                    Err(e) => tracing::warn!("確認卡語音辨識失敗：{e:#}"),
                }
            });
            return;
        }
        self.start_turn(TurnInput::Audio(clip));
    }

    /// 觸控語意動作。
    pub fn ui_action(&self, action: UiAction, request_id: Option<String>, app_id: Option<String>) {
        let rt = self.inner.rt.clone();
        let entry = LogEntry::new(
            &self.inner.session_id,
            &self.inner.device_id,
            "ui_action",
            json!({"action": action, "request_id": request_id, "app_id": app_id}),
        );
        tokio::spawn(async move { rt.session_log.append(entry).await });
        match action {
            UiAction::Wake => self.wake(),
            UiAction::Cancel | UiAction::Dismiss => self.cancel(),
            UiAction::Confirm | UiAction::Reject => {
                let mut st = self.lock();
                let matches = st
                    .confirm
                    .as_ref()
                    .is_some_and(|c| request_id.as_deref().is_none_or(|r| r == c.request_id));
                if matches {
                    if let Some(c) = st.confirm.take() {
                        let _ = c.tx.send(action == UiAction::Confirm);
                    }
                } else {
                    tracing::debug!(device = %self.inner.device_id, "忽略不相符的 {action:?}");
                }
            }
            UiAction::Retry => {
                let input = {
                    let mut st = self.lock();
                    let matches = st
                        .retry
                        .as_ref()
                        .is_some_and(|r| request_id.as_deref().is_none_or(|id| id == r.request_id));
                    if matches {
                        st.retry.take().map(|r| r.input)
                    } else {
                        None
                    }
                };
                match input {
                    Some(input) => self.start_turn(input),
                    None => tracing::debug!(device = %self.inner.device_id, "沒有可重試的工作"),
                }
            }
            UiAction::GoHome => {
                self.end_follow_up();
                self.navigate(Base::Home);
            }
            UiAction::GoStandby => {
                self.cancel();
                self.navigate(Base::Standby);
            }
            UiAction::OpenApp => match app_id.filter(|a| !a.is_empty()) {
                Some(app_id) => {
                    self.end_follow_up();
                    self.navigate(Base::App { app_id });
                }
                None => tracing::warn!(device = %self.inner.device_id, "open_app 缺少 app_id"),
            },
        }
    }

    /// TTS 播放完畢。
    pub fn playback_done(&self, utterance_id: &str) {
        let mut st = self.lock();
        if st.utterance.as_deref() == Some(utterance_id) {
            st.utterance = None;
            if st.phase == Phase::Responding {
                self.go_follow_up(&mut st);
            }
        }
    }

    /// 此裝置所有連線都斷了：待確認的工作視為取消，聆聽中則回到 idle。
    pub fn disconnected(&self) {
        let mut st = self.lock();
        if let Some(c) = st.confirm.take() {
            let _ = c.tx.send(false);
        }
        st.mic_on = false;
        if matches!(st.phase, Phase::Listening | Phase::FollowUp) {
            self.go_idle(&mut st);
        }
    }

    /// 取消目前的一切，回到 idle。
    pub fn cancel(&self) {
        let mut st = self.lock();
        self.inner.cancel_turn(&mut st);
        self.inner.stop_audio(&mut st);
        self.go_idle(&mut st);
    }

    /// 使用者自己點了畫面（回首頁、開應用程式）＝不打算再追問：結束 follow_up，
    /// 免得「我在這裡」繼續蓋住使用者剛選的畫面。處理中的工作不受影響。
    fn end_follow_up(&self) {
        let mut st = self.lock();
        if st.phase == Phase::FollowUp {
            self.go_idle(&mut st);
        }
    }

    /// 切換底層畫面（不影響進行中的對話）。
    pub fn navigate(&self, base: Base) {
        let mut st = self.lock();
        if st.base != base {
            st.base = base;
            self.inner.emit_ui(&st);
        }
    }

    // ───────────── 內部 ─────────────

    fn lock(&self) -> MutexGuard<'_, State> {
        self.inner.state.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn go_idle(&self, st: &mut State) {
        st.utterance = None;
        st.retry = None;
        self.inner.transition(st, Phase::Idle, None, None);
    }

    /// 進入 follow_up（開麥克風等追問）。
    ///
    /// 從回覆進來時，卡片留在畫面上直到追問結束（麥克風已經開著，
    /// 使用者看著卡片就能接著說），時間到再收起來。
    fn go_follow_up(&self, st: &mut State) {
        st.utterance = None;
        st.woke_by_tap = false;
        let keep =
            self.inner.rt.conversation.keep_card_in_follow_up && st.phase == Phase::Responding;
        let card = if keep { st.card.clone() } else { None };
        let e = self.inner.transition(st, Phase::FollowUp, None, card);
        self.schedule(self.inner.rt.conversation.follow_up_timeout, e, Phase::Idle);
    }

    /// 在 `after` 之後，若 phase 沒有再變動，轉到 `target`（Idle 或 FollowUp）。
    fn schedule(&self, after: Duration, epoch: u64, target: Phase) {
        let weak: Weak<Inner> = Arc::downgrade(&self.inner);
        tokio::spawn(async move {
            tokio::time::sleep(after).await;
            let Some(inner) = weak.upgrade() else { return };
            let conv = Conversation { inner };
            let mut st = conv.lock();
            if st.epoch != epoch {
                return;
            }
            match target {
                Phase::FollowUp => conv.go_follow_up(&mut st),
                // 點了螢幕卻一直沒聽到聲音：不要默默回到時鐘，用文字說明（聽障者只看畫面）
                Phase::Idle if st.phase == Phase::Listening && st.woke_by_tap => {
                    st.woke_by_tap = false;
                    let card = Card::Speech {
                        text:
                            "沒有聽到聲音。可以再點一次螢幕說話，或點左下角的「⌨ 打字」改用打字。"
                                .into(),
                    };
                    let e = conv
                        .inner
                        .transition(&mut st, Phase::Responding, None, Some(card));
                    drop(st);
                    conv.schedule(
                        conv.inner.rt.conversation.no_speaker_delay * 5, // 停久一點，只看畫面的人才讀得完
                        e,
                        Phase::Idle,
                    );
                }
                _ => {
                    conv.inner.cancel_turn(&mut st);
                    conv.go_idle(&mut st);
                }
            }
        });
    }

    fn start_turn(&self, input: TurnInput) {
        let (turn_id, cancel) = {
            let mut st = self.lock();
            // 前一句還在思考（工具還沒做完）就來了新的一句：記下前一句
            let prev = (st.turn.is_some() && st.phase == Phase::Thinking)
                .then(|| st.transcript.clone())
                .flatten();
            self.inner.cancel_turn(&mut st);
            self.inner.stop_audio(&mut st);
            st.retry = None;
            let id = st.next_turn_id;
            st.interrupted = prev.map(|p| (id, p));
            st.next_turn_id += 1;
            let cancel = CancellationToken::new();
            st.turn = Some(TurnHandle {
                id,
                cancel: cancel.clone(),
            });
            let transcript = match &input {
                TurnInput::Text(t) => Some(t.clone()),
                TurnInput::Audio(_) => None,
            };
            self.inner
                .transition(&mut st, Phase::Thinking, transcript, None);
            (id, cancel)
        };
        let conv = self.clone();
        let personal = self.inner.personal_prompt.borrow().clone();
        tokio::spawn(async move { conv.run_turn(turn_id, cancel, input, personal).await });
    }

    fn is_current(st: &State, turn_id: u64) -> bool {
        st.turn.as_ref().is_some_and(|t| t.id == turn_id)
    }

    async fn log(&self, kind: &str, data: Value) {
        let entry = LogEntry::new(&self.inner.session_id, &self.inner.device_id, kind, data);
        self.inner.rt.session_log.append(entry).await;
    }

    async fn run_turn(
        &self,
        turn_id: u64,
        cancel: CancellationToken,
        input: TurnInput,
        personal: String,
    ) {
        let rt = self.inner.rt.clone();

        // 1. 取得文字（語音先 STT）
        let text = match &input {
            TurnInput::Text(t) => t.clone(),
            TurnInput::Audio(clip) => {
                let Some(speech) = rt.speech.clone() else {
                    self.show_error(
                        turn_id,
                        "無法辨識語音",
                        "沒有設定語音辨識服務",
                        input.clone(),
                        false,
                    );
                    return;
                };
                let result = tokio::select! {
                    r = speech.transcribe(clip) => r,
                    _ = cancel.cancelled() => return,
                };
                match result {
                    Ok(t) if !t.trim().is_empty() => {
                        let mut st = self.lock();
                        if !Self::is_current(&st, turn_id) {
                            return;
                        }
                        st.transcript = Some(t.clone());
                        self.inner.emit_ui(&st);
                        t
                    }
                    Ok(_) => {
                        // 沒聽到內容：追問時的雜音安靜回到 idle；使用者點螢幕後卻沒聽到，要說一聲
                        let tapped = {
                            let mut st = self.lock();
                            if !Self::is_current(&st, turn_id) {
                                return;
                            }
                            let tapped = std::mem::take(&mut st.woke_by_tap);
                            if !tapped {
                                st.turn = None;
                                self.go_idle(&mut st);
                            }
                            tapped
                        };
                        if tapped {
                            self.respond(
                                turn_id,
                                Card::Speech {
                                    text: "剛剛沒聽清楚，可以再說一次嗎？".into(),
                                },
                            )
                            .await;
                        }
                        return;
                    }
                    Err(e) => {
                        tracing::warn!(device = %self.inner.device_id, "語音辨識失敗：{e:#}");
                        self.log("error", json!({"stage": "stt", "error": format!("{e:#}")}))
                            .await;
                        self.show_error(
                            turn_id,
                            "語音辨識失敗",
                            &format!("{e:#}"),
                            input.clone(),
                            true,
                        );
                        return;
                    }
                }
            }
        };
        self.log("user", json!({"text": text})).await;

        // 2. 路由器
        let (base, phase) = {
            let st = self.lock();
            (st.base.clone(), st.phase)
        };
        for router in &rt.routers {
            let ctx = RouteContext {
                text: &text,
                base: &base,
                phase,
            };
            if let RouteOutcome::Handled(action) = router.route(&ctx).await {
                self.log(
                    "router",
                    json!({"router": router.name(), "action": format!("{action:?}")}),
                )
                .await;
                self.apply_route(turn_id, action).await;
                return;
            }
        }

        // 3. Agent loop
        let screen = match &self.lock().base {
            Base::Standby => "待機時鐘".to_string(),
            Base::Home => "主畫面".to_string(),
            Base::App { app_id } => crate::builtin::app_label(app_id).to_string(),
        };
        let preference = if personal.is_empty() {
            String::new()
        } else {
            format!("\n\n使用者的個人偏好（在符合以上規則時採用）：\n{personal}")
        };
        let mut messages = vec![ChatMessage::system(format!(
            "{}{preference}

現在時間：{}（使用者說「十分鐘後」「明天」等相對時間時，以此換算）
目前畫面：{screen}",
            rt.system_prompt,
            now_text()
        ))];
        {
            let mut st = self.lock();
            let ttl = rt.conversation.history_ttl;
            if st.last_turn_at.is_some_and(|t| t.elapsed() > ttl) {
                st.history.clear();
                st.actions.clear();
            }
            if !st.actions.is_empty() {
                let list = st.actions.iter().cloned().collect::<Vec<_>>().join("；");
                // 併進第一則系統訊息，不另外多一則（訊息結構保持 system → 記憶 → user）
                if let Some(sys) = messages[0].content.as_mut() {
                    sys.push_str(&format!(
                        "

這段對話裡你已經完成的操作（只用來回答「剛剛做了什麼」，照這份說、不要多也不要少；新的要求一律要呼叫工具才算做了）：{list}"
                    ));
                }
            }
            messages.extend(st.history.iter().flatten().cloned());
        }
        let interrupted = {
            let mut st = self.lock();
            match st.interrupted.take() {
                Some((id, prev)) if id == turn_id => Some(prev),
                other => {
                    st.interrupted = other;
                    None
                }
            }
        };
        // 兩句併成一句交給模型（小模型會忽略系統提醒，但一句多件事處理得很好）；
        // 後一句是「算了不要」時，併在一起模型也看得懂是取消
        let text = match interrupted.filter(|p| p.trim() != text.trim()) {
            Some(prev) => format!(
                "{}。{}",
                prev.trim().trim_end_matches(['。', '，', ',']),
                text.trim()
            ),
            None => text,
        };
        messages.push(ChatMessage::user(text.clone()));
        if let Some(note) = correction_note(&text) {
            messages.push(ChatMessage::system(note));
        }
        let executor = Arc::new(TurnExecutor {
            conv: self.clone(),
            turn_id,
            cancel: cancel.clone(),
            confirmed_tools: Mutex::default(),
        });
        let result = rt
            .agent_loop
            .run(LoopInput {
                messages,
                tools: rt.tool_specs(),
                llm: rt.llm.clone(),
                executor,
                cancel: cancel.clone(),
            })
            .await;

        match result {
            Err(LoopError::Cancelled) => {
                let mut st = self.lock();
                if Self::is_current(&st, turn_id) {
                    st.turn = None;
                    self.go_idle(&mut st);
                }
            }
            Err(LoopError::Llm(e)) => {
                tracing::warn!(device = %self.inner.device_id, "模型呼叫失敗：{e}");
                self.log("error", json!({"stage": "llm", "error": e})).await;
                if rt.update_status(|s| s.model_online = false) {
                    self.refresh_status();
                }
                self.show_error(turn_id, "模型暫時無法使用", &e, input, true);
            }
            Err(e @ LoopError::MaxSteps(_)) => {
                self.log("error", json!({"stage": "loop", "error": e.to_string()}))
                    .await;
                self.show_error(turn_id, "任務失敗", &e.to_string(), input, true);
            }
            Ok(outcome) => {
                if rt.update_status(|s| s.model_online = true) {
                    self.refresh_status();
                }
                if !outcome.actions.is_empty() {
                    let at = chrono::Local::now().format("%H:%M");
                    let mut st = self.lock();
                    for a in &outcome.actions {
                        st.actions
                            .push_back(format!("{at} {}", a.trim_end_matches('。')));
                    }
                    while st.actions.len() > 20 {
                        st.actions.pop_front();
                    }
                }
                if let Some(card) = outcome.card {
                    self.remember(&text, outcome.new_messages, &card.speech_text());
                    self.log("assistant", json!({"card": card})).await;
                    self.respond(turn_id, card).await;
                } else if let Some(f) = outcome.last_failure {
                    self.log(
                        "error",
                        json!({"stage": "tool", "tool": f.tool, "error": f.error}),
                    )
                    .await;
                    self.show_error(turn_id, "任務失敗", &f.error, input, f.retryable);
                } else {
                    let reply = outcome
                        .text
                        .map(|t| crate::llm::clean_speech(&t))
                        .filter(|t| !t.is_empty())
                        .unwrap_or_else(|| "好的。".into());
                    self.remember(&text, outcome.new_messages, &reply);
                    self.log("assistant", json!({"text": reply})).await;
                    self.respond(turn_id, Card::Speech { text: reply }).await;
                }
            }
        }
    }

    /// 記住這一輪。保留工具呼叫與結果：模型看得到「事實是查來的」，才不會越聊越只用文字編答案。
    /// 只有最近 `history_tool_turns` 輪保留工具訊息（省上下文），更早的輪只留問與答。
    fn remember(&self, user: &str, loop_messages: Vec<ChatMessage>, answer: &str) {
        let conf = &self.inner.rt.conversation;
        let mut turn = vec![ChatMessage::user(user)];
        turn.extend(loop_messages.into_iter().filter(|m| {
            // 系統提醒不留；模型最後的原始文字由整理過的 answer 取代
            m.role == "tool"
                || (m.role == "assistant" && m.tool_calls.as_ref().is_some_and(|c| !c.is_empty()))
        }));
        turn.push(ChatMessage::assistant(answer));
        let mut st = self.lock();
        st.history.push_back(turn);
        st.last_turn_at = Some(std::time::Instant::now());
        let max_turns = (conf.history_messages / 2).max(1);
        while st.history.len() > max_turns {
            st.history.pop_front();
        }
        let keep_tools = conf.history_tool_turns;
        let len = st.history.len();
        for (i, turn) in st.history.iter_mut().enumerate() {
            if i + keep_tools < len {
                turn.retain(|m| {
                    m.role == "user" || (m.role == "assistant" && m.tool_calls.is_none())
                });
            }
        }
    }

    async fn apply_route(&self, turn_id: u64, action: RouteAction) {
        match action {
            RouteAction::Navigate(base) => {
                let mut st = self.lock();
                if Self::is_current(&st, turn_id) {
                    st.turn = None;
                    st.base = base;
                    self.go_idle(&mut st);
                }
            }
            RouteAction::Cancel => {
                // 說「不用／算了」：回一句短話讓人知道聽到了，並照常等追問。
                // 「不用。把客廳燈打開」常被切成兩段，後半句在思考時麥克風已關、沒錄到；
                // 繼續收音，使用者看到「好的」就能接著把要求講完。
                self.respond(
                    turn_id,
                    Card::Speech {
                        text: "好的，有需要再叫我。".into(),
                    },
                )
                .await;
            }
            RouteAction::Respond(card) => self.respond(turn_id, card).await,
        }
    }

    /// 顯示回覆卡片，接著（可能）播放 TTS，最後進入 follow_up。
    async fn respond(&self, turn_id: u64, card: Card) {
        let rt = self.inner.rt.clone();
        let speech_text = card.speech_text();
        let (epoch, speaker) = {
            let mut st = self.lock();
            if !Self::is_current(&st, turn_id) {
                return;
            }
            st.turn = None;
            let transcript = st.transcript.clone();
            let e = self
                .inner
                .transition(&mut st, Phase::Responding, transcript, Some(card));
            st.card_shown_at = Some(std::time::Instant::now());
            (e, st.caps.speaker)
        };
        let delay = rt.conversation.no_speaker_delay;
        let speech = rt
            .speech
            .clone()
            .filter(|_| speaker && rt.conversation.tts_enabled);
        let Some(speech) = speech.filter(|_| !speech_text.trim().is_empty()) else {
            self.schedule(delay, epoch, Phase::FollowUp);
            return;
        };
        match speech.synthesize(&speech_text).await {
            Ok(audio) => {
                let id = uuid::Uuid::new_v4().simple().to_string();
                rt.tts_cache.insert(id.clone(), audio);
                let mut st = self.lock();
                if st.epoch != epoch {
                    return;
                }
                st.utterance = Some(id.clone());
                self.inner.emit(ServerMessage::PlayAudio {
                    url: format!("/api/tts/{id}"),
                    utterance_id: id,
                    text: speech_text,
                });
                // 保險：客戶端沒有回報 playback_done 時，仍會進入 follow_up
                drop(st);
                self.schedule(rt.conversation.follow_up_timeout, epoch, Phase::FollowUp);
            }
            Err(e) => {
                tracing::warn!(device = %self.inner.device_id, "TTS 失敗，略過語音：{e:#}");
                self.schedule(delay, epoch, Phase::FollowUp);
            }
        }
    }

    fn show_error(
        &self,
        turn_id: u64,
        title: &str,
        reason: &str,
        input: TurnInput,
        retryable: bool,
    ) {
        let mut st = self.lock();
        if !Self::is_current(&st, turn_id) {
            return;
        }
        st.turn = None;
        let request_id = uuid::Uuid::new_v4().to_string();
        let actions = if retryable {
            vec![ErrorAction::Retry, ErrorAction::Cancel]
        } else {
            vec![ErrorAction::Cancel]
        };
        st.retry = retryable.then(|| RetryInfo {
            request_id: request_id.clone(),
            input,
        });
        let card = Card::Error {
            request_id: Some(request_id),
            title: title.into(),
            reason: reason.into(),
            actions,
        };
        let transcript = st.transcript.clone();
        let e = self
            .inner
            .transition(&mut st, Phase::Error, transcript, Some(card));
        drop(st);
        self.schedule(self.inner.rt.conversation.error_timeout, e, Phase::Idle);
    }
}

impl Inner {
    fn snapshot_of(&self, st: &State) -> UiSnapshot {
        UiSnapshot {
            base: st.base.clone(),
            conversation: ConversationView {
                phase: st.phase,
                presentation: presentation_for(&st.base, st.phase, st.card.as_ref()),
                transcript: st.transcript.clone(),
                card: st.card.clone(),
            },
            status: self.rt.status(),
        }
    }

    fn emit(&self, msg: ServerMessage) {
        let _ = self.tx.send(msg);
    }

    fn emit_ui(&self, st: &State) {
        self.emit(ServerMessage::Ui {
            ui: self.snapshot_of(st),
        });
    }

    /// phase 轉換：更新、推送畫面、同步麥克風，回傳新的 epoch。
    fn transition(
        &self,
        st: &mut State,
        phase: Phase,
        transcript: Option<String>,
        card: Option<Card>,
    ) -> u64 {
        st.phase = phase;
        st.transcript = transcript;
        st.card = card;
        st.epoch += 1;
        self.emit_ui(st);
        self.sync_mic(st);
        st.epoch
    }

    fn sync_mic(&self, st: &mut State) {
        // 確認卡顯示中也收音：可以用說的回答「確定／先不要」
        let want = st.caps.mic
            && matches!(
                st.phase,
                Phase::Listening | Phase::FollowUp | Phase::Confirming
            );
        if want != st.mic_on {
            st.mic_on = want;
            // 麥克風由 agent 關閉（取消、逾時、離開聆聽）後才送到的語音是殘留的，不可當成一句話；
            // 正常說完（VAD 結束）時語音會先到、之後才關麥克風，不受影響。
            st.drop_next_audio = !want;
            self.emit(ServerMessage::Capture {
                mic: want,
                camera: false,
                camera_interval_ms: None,
            });
        }
    }

    fn cancel_turn(&self, st: &mut State) {
        if let Some(t) = st.turn.take() {
            t.cancel.cancel();
        }
        if let Some(c) = st.confirm.take() {
            let _ = c.tx.send(false);
        }
    }

    fn stop_audio(&self, st: &mut State) {
        if st.utterance.take().is_some() {
            self.emit(ServerMessage::StopAudio);
        }
    }
}

/// 在一輪對話中執行工具：處理確認卡、working 卡、進度與副作用。
struct TurnExecutor {
    conv: Conversation,
    turn_id: u64,
    cancel: CancellationToken,
    /// 這一輪使用者已經確認過的工具：同一句話裡的第二次呼叫（「開會跟週會都刪掉」）不再跳第二張確認卡
    confirmed_tools: Mutex<std::collections::HashSet<String>>,
}

/// 從工具描述取一個簡短標題。
fn short_title(description: &str) -> String {
    let first = description
        .split(['，', '。', ',', '.', '；', '\n'])
        .next()
        .unwrap_or(description)
        .trim();
    first.chars().take(24).collect()
}

#[async_trait]
impl ToolExecutor for TurnExecutor {
    async fn execute(&self, call: &ToolCall) -> ToolOutput {
        let conv = &self.conv;
        let rt = conv.inner.rt.clone();
        let name = call.function.name.clone();
        let args: Value = if call.function.arguments.trim().is_empty() {
            json!({})
        } else {
            match serde_json::from_str(&call.function.arguments) {
                // 模型偶爾用簡體填參數（「吃药」），技能用名稱比對就找不到「吃藥」
                Ok(v) => crate::llm::traditional_args(v),
                Err(e) => return ToolOutput::failure(format!("工具參數不是合法 JSON：{e}"), false),
            }
        };
        conv.log("tool_call", json!({"tool": name, "args": args}))
            .await;
        let Some(tool) = rt.tools.get(&name) else {
            return ToolOutput::failure(format!("沒有名為「{name}」的工具"), false);
        };
        let meta = tool.meta();
        let spec = tool.spec().clone();

        // 確認卡
        let already_confirmed = self
            .confirmed_tools
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .contains(&name);
        if meta.confirm && !already_confirmed {
            let request_id = uuid::Uuid::new_v4().to_string();
            let question = match &meta.confirm_template {
                Some(t) => fill_template(t, &args),
                None => format!("確定要執行「{}」嗎？", short_title(&spec.description)),
            };
            let timeout = rt.conversation.confirm_timeout;
            let (tx, rx) = oneshot::channel();
            {
                let mut st = conv.lock();
                if !Conversation::is_current(&st, self.turn_id) {
                    return ToolOutput::cancelled();
                }
                st.confirm = Some(PendingConfirm {
                    request_id: request_id.clone(),
                    tx,
                });
                let card = Card::Confirm {
                    request_id: request_id.clone(),
                    question,
                    // 有麥克風時告訴使用者可以用說的（確認期間也在收音）
                    detail: st.caps.mic.then(|| {
                        "可以按按鈕，或直接說（打字也行）「確定」或「先不要」".to_string()
                    }),
                    icon: None,
                    // 「確定要取消鬧鐘嗎？」配「取消」按鈕會被誤會成「把鬧鐘取消」
                    confirm_label: "確定".into(),
                    cancel_label: "先不要".into(),
                    timeout_s: timeout.as_secs() as u32,
                };
                let transcript = st.transcript.clone();
                conv.inner
                    .transition(&mut st, Phase::Confirming, transcript, Some(card));
            }
            let mut timed_out = false;
            let confirmed = tokio::select! {
                r = tokio::time::timeout(timeout, rx) => {
                    timed_out = r.is_err();
                    matches!(r, Ok(Ok(true)))
                }
                _ = self.cancel.cancelled() => false,
            };
            {
                let mut st = conv.lock();
                if st
                    .confirm
                    .as_ref()
                    .is_some_and(|c| c.request_id == request_id)
                {
                    st.confirm = None;
                }
                if confirmed && Conversation::is_current(&st, self.turn_id) && !meta.long_running {
                    let transcript = st.transcript.clone();
                    conv.inner
                        .transition(&mut st, Phase::Thinking, transcript, None);
                }
            }
            conv.log("confirm", json!({"tool": name, "confirmed": confirmed}))
                .await;
            if confirmed {
                self.confirmed_tools
                    .lock()
                    .unwrap_or_else(|e| e.into_inner())
                    .insert(name.clone());
            }
            if !confirmed {
                if self.cancel.is_cancelled() {
                    return ToolOutput::cancelled();
                }
                // 使用者按取消或倒數到了：說一聲，不要默默消失（不然不知道到底做了沒）
                return ToolOutput::success("使用者取消了，這個動作沒有執行。").with_card(
                    Card::Speech {
                        // 逾時要說清楚是「沒回應所以沒做」，不然走開回來的人以為被拒絕
                        text: if timed_out {
                            "剛剛沒有收到確認，所以我沒有執行，什麼都沒有變更。要的話可以再說一次。"
                        } else {
                            "好，不做了，什麼都沒有變更。"
                        }
                        .into(),
                    },
                );
            }
        }

        // working 卡與進度
        let mut ctx = ToolContext::new(conv.inner.device_id.clone());
        ctx.cancel = self.cancel.child_token();
        ctx.locale = rt.conversation.locale.clone();
        let mut progress_task = None;
        if meta.long_running {
            let request_id = uuid::Uuid::new_v4().to_string();
            {
                let mut st = conv.lock();
                if !Conversation::is_current(&st, self.turn_id) {
                    return ToolOutput::cancelled();
                }
                let card = Card::Working {
                    request_id: request_id.clone(),
                    title: short_title(&spec.description),
                    step: "處理中…".into(),
                    progress: None,
                    cancellable: true,
                };
                let transcript = st.transcript.clone();
                conv.inner
                    .transition(&mut st, Phase::Working, transcript, Some(card));
            }
            let (tx, mut rx) = mpsc::unbounded_channel();
            ctx.progress = Some(tx);
            let conv2 = conv.clone();
            let turn_id = self.turn_id;
            progress_task = Some(tokio::spawn(async move {
                while let Some(p) = rx.recv().await {
                    let mut st = conv2.lock();
                    if !Conversation::is_current(&st, turn_id) || st.phase != Phase::Working {
                        continue;
                    }
                    if let Some(Card::Working {
                        request_id: rid,
                        step,
                        progress,
                        ..
                    }) = st.card.as_mut()
                    {
                        if *rid != request_id {
                            continue;
                        }
                        *progress = p.progress;
                        if let Some(s) = p.step {
                            *step = s;
                        }
                    }
                    conv2.inner.emit_ui(&st);
                }
            }));
        }

        let out = tool.call(args, ctx).await;
        if let Some(t) = progress_task {
            t.abort();
        }

        {
            let mut st = conv.lock();
            if Conversation::is_current(&st, self.turn_id) {
                for effect in &out.effects {
                    match effect {
                        ToolEffect::Navigate(base) => {
                            st.base = base.clone();
                            conv.inner.emit_ui(&st);
                        }
                    }
                }
                if meta.long_running && !out.cancelled {
                    let transcript = st.transcript.clone();
                    conv.inner
                        .transition(&mut st, Phase::Thinking, transcript, None);
                }
            }
        }
        conv.log(
            "tool_result",
            json!({"tool": name, "ok": out.ok, "content": out.content, "error": out.error, "card": out.card}),
        )
        .await;
        out
    }
}

/// 本機時間，例如「2026-12-10 08:05（週四，早上）」。附上時段，模型才不會把凌晨說成晚上。
fn now_text() -> String {
    use chrono::{Datelike, Timelike};
    let now = chrono::Local::now();
    const WEEK: [&str; 7] = ["一", "二", "三", "四", "五", "六", "日"];
    format!(
        "{}（週{}，{}）",
        now.format("%Y-%m-%d %H:%M"),
        WEEK[now.weekday().num_days_from_monday() as usize],
        day_period(now.hour())
    )
}

/// 使用者這句話裡有改口（「二十二度，不對，二十六度」）：小模型常照第一個執行，
/// 額外提醒它以改口之後的內容為準。
fn correction_note(text: &str) -> Option<String> {
    const MARKERS: &[&str] = &[
        "不對",
        "不是不是",
        "我是說",
        "改成",
        "說錯",
        "啊不是",
        "阿不",
        "喔不是",
        "應該是",
    ];
    let (pos, marker) = MARKERS
        .iter()
        .filter_map(|m| text.rfind(m).map(|p| (p, *m)))
        .max_by_key(|(p, _)| *p)?;
    let after = text[pos + marker.len()..].trim_start_matches(['，', ',', '、', ' ', '：']);
    if after.trim().is_empty() {
        return None;
    }
    Some(format!(
        "（系統提醒）使用者在這句話裡改口了，請以「{marker}」之後的「{after}」為準，前面被改掉的內容不要執行。"
    ))
}

/// 口語時段。
fn day_period(hour: u32) -> &'static str {
    match hour {
        0..=4 => "凌晨",
        5..=10 => "早上",
        11..=12 => "中午",
        13..=17 => "下午",
        _ => "晚上",
    }
}

#[cfg(test)]
mod correction_tests {
    use super::correction_note;

    #[test]
    fn detects_self_correction() {
        let n = correction_note("客廳冷氣調到二十二度，不對，二十六度").unwrap();
        assert!(n.contains("「二十六度」"), "{n}");
        assert!(correction_note("把冷氣關掉").is_none());
        assert!(correction_note("不對").is_none());
    }
}

#[cfg(test)]
mod confirm_answer_tests {
    use super::confirm_answer;

    #[test]
    fn yes_no_words() {
        assert_eq!(confirm_answer("好。"), Some(true));
        assert_eq!(confirm_answer("確定"), Some(true));
        assert_eq!(confirm_answer("對，刪掉"), Some(true));
        assert_eq!(confirm_answer("先不要"), Some(false));
        assert_eq!(confirm_answer("不好"), Some(false));
        assert_eq!(confirm_answer("不用了"), Some(false));
        assert_eq!(confirm_answer("是哪兩個鬧鐘"), None);
        assert_eq!(confirm_answer("今天天氣怎麼樣呢我想知道"), None);
    }
}
