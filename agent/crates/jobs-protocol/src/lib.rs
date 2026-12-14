//! Ssun JOBS 通訊協定（web-ui ⇄ agent）。
//!
//! 本 crate 是協定的**唯一來源**：`docs/protocol.md` 是人讀版說明，兩者不一致時以這裡為準。
//! 修改後請執行 `cargo run -p jobs-protocol --bin export-schema` 重新產生
//! `protocol/schema/*.json`，並通知 web-ui 重新產生 TypeScript 型別。

use schemars::JsonSchema;
use serde::{Deserialize, Deserializer, Serialize};

/// 協定版本。不相容變更時加 1；agent 會拒絕版本不符的客戶端。
pub const PROTOCOL_VERSION: u32 = 2;

/// 帳號操作。密碼只出現在請求本文，禁止記錄或放入對話。
#[derive(Serialize, Deserialize, JsonSchema)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum AuthRequest {
    Register {
        username: String,
        email: String,
        phone: String,
        gender: Gender,
        age: u8,
        password: String,
        confirm_password: String,
    },
    Login {
        identifier: String,
        password: String,
    },
    ResetPassword {
        username: String,
        email: String,
        password: String,
        confirm_password: String,
    },
}

#[derive(Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Gender {
    Female,
    Male,
    Other,
    Undisclosed,
}

#[derive(Serialize, Deserialize, JsonSchema)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum AuthReply {
    SignedIn { username: String, token: String },
    Session { username: String },
    Registered,
    PasswordReset,
    SignedOut,
    Error { message: String },
}

/// 會員自己的設定。此回覆不進入裝置快照與對話紀錄。
#[derive(Serialize, Deserialize, JsonSchema)]
pub struct MemberSettings {
    pub username: String,
    pub email: String,
    pub phone: String,
    pub gender: Gender,
    pub age: u8,
    pub system_prompt: String,
    pub services: Vec<ServiceAccount>,
    pub agent_version: String,
    pub protocol: u32,
}

/// 備註只供本人辨識，並非平台授權。
#[derive(Serialize, Deserialize, JsonSchema)]
pub struct ServiceAccount {
    pub provider: ServiceProvider,
    pub note: String,
}

#[derive(Serialize, Deserialize, JsonSchema, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum ServiceProvider {
    AppleMusic,
    Google,
    Netflix,
}

#[derive(Serialize, Deserialize, JsonSchema)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum SettingsChange {
    SetPrompt {
        system_prompt: String,
    },
    SaveService {
        provider: ServiceProvider,
        note: String,
    },
    RemoveService {
        provider: ServiceProvider,
    },
}

/// 喚醒設定只公開聲紋的名稱與位置，不回傳聲紋向量。
#[derive(Serialize, Deserialize, JsonSchema)]
pub struct WakeSettings {
    pub keyword: String,
    pub revision: u32,
    pub prints: Vec<VoiceSlot>,
    /// 僅在比對時回傳。只控制免持喚醒，不能用來登入。
    #[serde(skip_serializing_if = "Option::is_none")]
    pub matched: Option<bool>,
}

#[derive(Serialize, Deserialize, JsonSchema)]
pub struct VoiceSlot {
    pub slot: u8,
    pub name: String,
}

/// 所有變更與比對必須基於最新版本，避免多台裝置互相覆寫。
#[derive(Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct WakeRequest {
    pub revision: u32,
    pub action: WakeAction,
}

#[derive(Serialize, Deserialize, JsonSchema)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum WakeAction {
    SetKeyword {
        keyword: String,
    },
    Enroll {
        slot: u8,
        name: String,
        embedding: Vec<f32>,
    },
    Rename {
        slot: u8,
        name: String,
    },
    Remove {
        slot: u8,
    },
    Verify {
        keyword: String,
        embedding: Option<Vec<f32>>,
    },
}

/// 已知的 app_id（base 為 `app` 時使用）。
pub mod app_ids {
    /// 雲監視器
    pub const CAMERA: &str = "camera";
    /// 雲端硬碟
    pub const DRIVE: &str = "drive";
    /// 文書處理
    pub const DOCS: &str = "docs";
    /// 智慧管家
    pub const HOME_BUTLER: &str = "home_butler";
    /// 個人設定
    pub const SETTINGS: &str = "settings";
    /// 全部已知 app_id
    pub const ALL: [&str; 5] = [CAMERA, DRIVE, DOCS, HOME_BUTLER, SETTINGS];
}

// ───────────────────────── Client → Agent ─────────────────────────

/// 客戶端 → agent 的 WebSocket 文字訊息。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ClientMessage {
    /// 連線後第一則訊息。
    Hello {
        protocol: u32,
        role: Role,
        device_id: String,
        capabilities: Capabilities,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        screen: Option<Screen>,
    },
    /// 心跳（每 15 秒），`t` 為毫秒時間戳。
    Ping { t: f64 },
    /// 文字輸入（等同說了這句話）。
    UserText { text: String },
    /// 觸控產生的語意動作（不送座標）。
    UiAction {
        action: UiAction,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        request_id: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        app_id: Option<String>,
    },
    /// 開始上傳一段語音；之後的 binary frame 為原始 PCM。
    AudioStart {
        stream_id: String,
        sample_rate: u32,
        channels: u8,
        encoding: AudioEncoding,
    },
    /// 一段語音結束。
    AudioEnd {
        stream_id: String,
        reason: AudioEndReason,
    },
    /// TTS 播放完畢。
    PlaybackDone { utterance_id: String },
}

/// 客戶端角色。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Body,
    Face,
    Debug,
}

/// 客戶端具備的裝置能力。
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
pub struct Capabilities {
    pub mic: bool,
    pub camera: bool,
    pub speaker: bool,
    pub touch: bool,
}

/// 螢幕尺寸（CSS 像素）。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
pub struct Screen {
    pub width: u32,
    pub height: u32,
}

/// 觸控語意動作。`open_app` 需帶 `app_id`。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum UiAction {
    Wake,
    Cancel,
    Confirm,
    Reject,
    Retry,
    Dismiss,
    GoHome,
    GoStandby,
    OpenApp,
}

/// 音訊編碼（目前只有 16-bit little-endian PCM）。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum AudioEncoding {
    PcmS16le,
}

/// 語音結束原因。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum AudioEndReason {
    Vad,
    Manual,
    Timeout,
}

// ───────────────────────── Agent → Client ─────────────────────────

/// agent → 客戶端的 WebSocket 文字訊息。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ServerMessage {
    /// 回應 `hello`。
    Welcome {
        protocol: u32,
        session_id: String,
        agent_version: String,
        ui: UiSnapshot,
    },
    /// 畫面狀態（整份）。
    Ui { ui: UiSnapshot },
    /// 回應 `ping`（原值帶回）。
    Pong { t: f64 },
    /// 要求開關收音／鏡頭。
    Capture {
        mic: bool,
        camera: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        camera_interval_ms: Option<u32>,
    },
    /// 播放 TTS；`url` 為 agent 上的相對路徑。
    PlayAudio {
        utterance_id: String,
        url: String,
        text: String,
    },
    /// 立即停止播放。
    StopAudio,
    /// 協定或執行錯誤（非 UI 卡片）。
    Error { code: String, message: String },
}

// ───────────────────────── UiSnapshot ─────────────────────────

/// 畫面狀態快照；任何變更都整份推送。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
pub struct UiSnapshot {
    pub base: Base,
    pub conversation: Conversation,
    pub status: Status,
}

impl Default for UiSnapshot {
    fn default() -> Self {
        Self {
            base: Base::Standby,
            conversation: Conversation::default(),
            status: Status::default(),
        }
    }
}

/// 底層畫面。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Base {
    Standby,
    Home,
    App { app_id: String },
}

/// 對話層。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
#[schemars(transform = require_all_properties)]
pub struct Conversation {
    pub phase: Phase,
    pub presentation: Presentation,
    /// 聆聽／思考時的字幕（使用者說的話）。
    pub transcript: Option<String>,
    pub card: Option<Card>,
}

impl Default for Conversation {
    fn default() -> Self {
        Self {
            phase: Phase::Idle,
            presentation: Presentation::Hidden,
            transcript: None,
            card: None,
        }
    }
}

/// 對話階段。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Idle,
    Listening,
    Thinking,
    Responding,
    Confirming,
    Working,
    Error,
    FollowUp,
}

/// 對話層呈現方式。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Presentation {
    Hidden,
    Expanded,
    Compact,
}

/// 狀態列資訊。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
#[schemars(transform = require_all_properties)]
pub struct Status {
    pub agent_online: bool,
    /// model-server / 雲端模型可用。
    pub model_online: bool,
    /// 待機畫面用的天氣，可為 null。
    pub weather: Option<WeatherStatus>,
}

impl Default for Status {
    fn default() -> Self {
        Self {
            agent_online: true,
            model_online: false,
            weather: None,
        }
    }
}

/// 待機畫面的天氣摘要。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
pub struct WeatherStatus {
    pub temp_c: f32,
    pub condition: String,
    /// 語意圖示名稱，例如 `partly_cloudy`。
    pub icon: String,
}

// ───────────────────────── Card ─────────────────────────

/// 對話卡片（以 `kind` 區分）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
#[serde(tag = "kind", rename_all = "snake_case")]
#[schemars(transform = require_working_progress)]
pub enum Card {
    /// UI-05 沉浸式語音回覆。
    Speech { text: String },
    /// UI-06 天氣。
    Weather {
        location: String,
        /// 例如「明日天氣」。
        day_label: String,
        temp_c: f32,
        condition: String,
        icon: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        rain_pct: Option<f32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        wind_kmh: Option<f32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        humidity_pct: Option<f32>,
        summary: String,
    },
    /// UI-06 泛用資訊卡。
    Info {
        title: String,
        body: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        items: Option<Vec<InfoItem>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        summary: Option<String>,
    },
    /// UI-07 快速完成（鬧鐘、計時器…）。
    QuickDone {
        title: String,
        #[serde(deserialize_with = "string_or_number")]
        value: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        caption: Option<String>,
        icon: QuickDoneIcon,
    },
    /// UI-08 / UI-13 設備控制。`confirmed=false` 只能顯示「指令已送出」。
    Device {
        room: String,
        device: String,
        device_icon: DeviceIcon,
        #[serde(deserialize_with = "string_or_number")]
        value: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        unit: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        attrs: Option<Vec<DeviceAttr>>,
        confirmed: bool,
        summary: String,
    },
    /// UI-09 等待確認；逾時／斷線＝取消。
    Confirm {
        request_id: String,
        question: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        detail: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        icon: Option<String>,
        confirm_label: String,
        cancel_label: String,
        timeout_s: u32,
    },
    /// UI-12A / UI-12B 執行中。`progress=null` 表示不確定進度。
    Working {
        request_id: String,
        title: String,
        step: String,
        /// 0–1；null → 不確定進度（不得假造百分比）。
        progress: Option<f32>,
        cancellable: bool,
    },
    /// UI-10 任務失敗；至少一個動作。
    Error {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        request_id: Option<String>,
        title: String,
        reason: String,
        actions: Vec<ErrorAction>,
    },
}

/// 資訊卡的一列。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
pub struct InfoItem {
    pub label: String,
    #[serde(deserialize_with = "string_or_number")]
    pub value: String,
}

/// 設備卡的附加屬性。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
pub struct DeviceAttr {
    pub icon: String,
    pub label: String,
}

/// 快速完成卡圖示。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum QuickDoneIcon {
    Alarm,
    Check,
    Timer,
    Reminder,
}

/// 設備圖示。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum DeviceIcon {
    Ac,
    Light,
    Fan,
    Tv,
    Generic,
}

/// 失敗卡可用的動作。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum ErrorAction {
    Retry,
    Cancel,
}

impl Card {
    /// 給 TTS 唸的文字。
    pub fn speech_text(&self) -> String {
        match self {
            Card::Speech { text } => text.clone(),
            Card::Weather { summary, .. } => summary.clone(),
            Card::Info {
                title,
                body,
                summary,
                ..
            } => summary
                .clone()
                .unwrap_or_else(|| format!("{title}。{body}")),
            Card::QuickDone {
                title,
                value,
                caption,
                ..
            } => match caption {
                Some(c) => format!("{title}，{c} {value}"),
                None => format!("{title}，{value}"),
            },
            Card::Device { summary, .. } => summary.clone(),
            Card::Confirm { question, .. } => question.clone(),
            Card::Working { title, step, .. } => format!("{title}，{step}"),
            Card::Error { title, reason, .. } => format!("{title}。{reason}"),
        }
    }
}

// ───────────────────────── HTTP ─────────────────────────

/// `GET /api/health` 回應。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, JsonSchema)]
pub struct HealthResponse {
    pub ok: bool,
    pub agent_version: String,
    pub protocol: u32,
    pub model_online: bool,
}

/// schema 調整：一律會序列化（可能為 null）的欄位標為 required，
/// 讓產生的 TypeScript 型別是 `T | null` 而不是可省略的 `T?`。
fn require_all_properties(schema: &mut schemars::Schema) {
    let Some(obj) = schema.as_object_mut() else {
        return;
    };
    let keys: Vec<serde_json::Value> = obj
        .get("properties")
        .and_then(|p| p.as_object())
        .map(|p| {
            p.keys()
                .map(|k| serde_json::Value::String(k.clone()))
                .collect()
        })
        .unwrap_or_default();
    obj.insert("required".into(), serde_json::Value::Array(keys));
}

/// schema 調整：`working` 卡的 `progress` 一律存在（可為 null）。
fn require_working_progress(schema: &mut schemars::Schema) {
    let Some(variants) = schema.get_mut("oneOf").and_then(|v| v.as_array_mut()) else {
        return;
    };
    for v in variants {
        let is_working =
            v.pointer("/properties/kind/const").and_then(|c| c.as_str()) == Some("working");
        if !is_working {
            continue;
        }
        if let Some(req) = v.get_mut("required").and_then(|r| r.as_array_mut()) {
            if !req.iter().any(|x| x == "progress") {
                req.push("progress".into());
            }
        }
    }
}

/// 接受字串或數字，一律存成字串（工具常把溫度等數值直接寫成數字）。
fn string_or_number<'de, D: Deserializer<'de>>(d: D) -> Result<String, D::Error> {
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum Sn {
        S(String),
        I(i64),
        F(f64),
    }
    Ok(match Sn::deserialize(d)? {
        Sn::S(s) => s,
        Sn::I(i) => i.to_string(),
        Sn::F(f) => f.to_string(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    fn roundtrip<T>(v: Value) -> T
    where
        T: Serialize + for<'de> Deserialize<'de>,
    {
        let parsed: T = serde_json::from_value(v.clone()).expect("parse");
        let back = serde_json::to_value(&parsed).unwrap();
        assert_eq!(normalize(back), normalize(v));
        parsed
    }

    /// 把整數數字轉成浮點，方便比較 26 與 26.0。
    fn normalize(v: Value) -> Value {
        match v {
            Value::Number(n) => json!(n.as_f64().unwrap()),
            Value::Array(a) => Value::Array(a.into_iter().map(normalize).collect()),
            Value::Object(o) => {
                Value::Object(o.into_iter().map(|(k, v)| (k, normalize(v))).collect())
            }
            other => other,
        }
    }

    #[test]
    fn client_messages_roundtrip() {
        let hello: ClientMessage = roundtrip(json!({
            "type": "hello", "protocol": PROTOCOL_VERSION, "role": "body", "device_id": "tablet-1",
            "capabilities": {"mic": true, "camera": false, "speaker": true, "touch": true},
            "screen": {"width": 1280, "height": 800}
        }));
        assert!(matches!(
            hello,
            ClientMessage::Hello {
                role: Role::Body,
                ..
            }
        ));
        roundtrip::<ClientMessage>(json!({"type": "ping", "t": 1700000000000.0}));
        roundtrip::<ClientMessage>(json!({"type": "user_text", "text": "明天天氣如何"}));
        roundtrip::<ClientMessage>(
            json!({"type": "ui_action", "action": "open_app", "app_id": "camera"}),
        );
        roundtrip::<ClientMessage>(
            json!({"type": "ui_action", "action": "confirm", "request_id": "r1"}),
        );
        roundtrip::<ClientMessage>(json!({"type": "ui_action", "action": "go_standby"}));
        roundtrip::<ClientMessage>(json!({
            "type": "audio_start", "stream_id": "s1", "sample_rate": 16000, "channels": 1, "encoding": "pcm_s16le"
        }));
        roundtrip::<ClientMessage>(
            json!({"type": "audio_end", "stream_id": "s1", "reason": "vad"}),
        );
        roundtrip::<ClientMessage>(json!({"type": "playback_done", "utterance_id": "u1"}));
    }

    #[test]
    fn server_messages_roundtrip() {
        let snapshot = json!({
            "base": {"kind": "standby"},
            "conversation": {"phase": "idle", "presentation": "hidden", "transcript": null, "card": null},
            "status": {"agent_online": true, "model_online": true,
                       "weather": {"temp_c": 26, "condition": "晴時多雲", "icon": "partly_cloudy"}}
        });
        let ui: UiSnapshot = roundtrip(snapshot.clone());
        assert_eq!(ui.base, Base::Standby);
        roundtrip::<ServerMessage>(json!({
            "type": "welcome", "protocol": PROTOCOL_VERSION, "session_id": "abc", "agent_version": "0.1.0", "ui": snapshot
        }));
        roundtrip::<ServerMessage>(json!({"type": "pong", "t": 12.5}));
        roundtrip::<ServerMessage>(json!({"type": "capture", "mic": true, "camera": false}));
        roundtrip::<ServerMessage>(
            json!({"type": "capture", "mic": false, "camera": true, "camera_interval_ms": 1000}),
        );
        roundtrip::<ServerMessage>(
            json!({"type": "play_audio", "utterance_id": "u1", "url": "/api/tts/u1", "text": "好的"}),
        );
        roundtrip::<ServerMessage>(json!({"type": "stop_audio"}));
        roundtrip::<ServerMessage>(
            json!({"type": "error", "code": "protocol_mismatch", "message": "x"}),
        );
        roundtrip::<Base>(json!({"kind": "app", "app_id": "camera"}));
    }

    #[test]
    fn cards_roundtrip() {
        let cards = [
            json!({"kind": "speech", "text": "你好"}),
            json!({"kind": "weather", "location": "高雄", "day_label": "明日天氣", "temp_c": 28, "condition": "晴",
                   "icon": "sunny", "rain_pct": 10, "wind_kmh": 12, "humidity_pct": 70, "summary": "明天高雄晴，28 度"}),
            json!({"kind": "info", "title": "行程", "body": "今天有兩個會議",
                   "items": [{"label": "10:00", "value": "週會"}], "summary": "今天有兩個會議"}),
            json!({"kind": "info", "title": "t", "body": "b"}),
            json!({"kind": "quick_done", "title": "鬧鐘已設定", "value": "07:00", "caption": "明天早上", "icon": "alarm"}),
            json!({"kind": "device", "room": "客廳", "device": "冷氣", "device_icon": "ac", "value": "26", "unit": "°C",
                   "attrs": [{"icon": "fan", "label": "自動風速"}], "confirmed": false, "summary": "已送出指令"}),
            json!({"kind": "confirm", "request_id": "r1", "question": "確定要關閉客廳冷氣嗎？", "detail": "d",
                   "icon": "ac", "confirm_label": "確認", "cancel_label": "取消", "timeout_s": 30}),
            json!({"kind": "working", "request_id": "r2", "title": "撰寫報告", "step": "搜尋資料", "progress": null, "cancellable": true}),
            json!({"kind": "working", "request_id": "r2", "title": "撰寫報告", "step": "撰寫中", "progress": 0.5, "cancellable": false}),
            json!({"kind": "error", "request_id": "r3", "title": "任務失敗", "reason": "無法連線", "actions": ["retry", "cancel"]}),
        ];
        for c in cards {
            roundtrip::<Card>(c);
        }
    }

    #[test]
    fn device_value_accepts_number() {
        let c: Card =
            serde_json::from_value(json!({"kind": "device", "room": "客廳", "device": "冷氣",
            "device_icon": "ac", "value": 26, "confirmed": true, "summary": "s"}))
            .unwrap();
        match c {
            Card::Device { value, .. } => assert_eq!(value, "26"),
            _ => unreachable!(),
        }
    }

    #[test]
    fn working_progress_serializes_null() {
        let c = Card::Working {
            request_id: "r".into(),
            title: "t".into(),
            step: "s".into(),
            progress: None,
            cancellable: true,
        };
        let v = serde_json::to_value(c).unwrap();
        assert_eq!(v["progress"], Value::Null);
    }
}
