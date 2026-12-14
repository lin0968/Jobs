//! WebSocket `/ws`：hello 握手、心跳、文字／觸控／語音輸入，並轉送該裝置的畫面更新。

use std::sync::Arc;
use std::time::Duration;

use crate::auth::Session;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::State;
use axum::response::Response;
use axum::Extension;
use futures_util::{SinkExt, StreamExt};
use jobs_core::{AudioClip, Conversation};
use jobs_protocol::{ClientMessage, ServerMessage, PROTOCOL_VERSION};
use tokio::sync::{broadcast, mpsc};

use crate::state::AppState;

/// 單一語音最長 60 秒。
const MAX_AUDIO_SECONDS: usize = 60;

pub(crate) async fn ws_handler(
    ws: WebSocketUpgrade,
    State(app): State<Arc<AppState>>,
    Extension(session): Extension<Arc<Session>>,
) -> Response {
    ws.protocols(["jobs-v2"])
        .on_upgrade(move |socket| handle_socket(app, session, socket))
}

fn to_text(msg: &ServerMessage) -> Message {
    Message::Text(serde_json::to_string(msg).unwrap_or_default().into())
}

fn error_msg(code: &str, message: impl Into<String>) -> Message {
    to_text(&ServerMessage::Error {
        code: code.into(),
        message: message.into(),
    })
}

struct AudioBuf {
    stream_id: String,
    sample_rate: u32,
    channels: u8,
    pcm: Vec<u8>,
    max_bytes: usize,
}

async fn handle_socket(app: Arc<AppState>, session: Arc<Session>, socket: WebSocket) {
    let (mut sink, mut stream) = socket.split();
    let (out_tx, mut out_rx) = mpsc::unbounded_channel::<Message>();
    let writer = tokio::spawn(async move {
        while let Some(m) = out_rx.recv().await {
            let close = matches!(m, Message::Close(_));
            if sink.send(m).await.is_err() || close {
                break;
            }
        }
        let _ = sink.close().await;
    });

    // 1. 等待 hello
    let hello = tokio::time::timeout(Duration::from_secs(15), async {
        while let Some(Ok(msg)) = stream.next().await {
            match msg {
                Message::Text(t) => return Some(t.to_string()),
                Message::Close(_) => return None,
                _ => continue,
            }
        }
        None
    });
    let first = tokio::select! {
        biased;
        _ = session.ended() => None,
        first = hello => first.ok().flatten(),
    };
    let Some(first) = first else {
        drop(out_tx);
        let _ = writer.await;
        return;
    };
    let (device_id, caps, role) = match serde_json::from_str::<ClientMessage>(&first) {
        Ok(ClientMessage::Hello {
            protocol,
            role,
            device_id,
            capabilities,
            ..
        }) => {
            if protocol != PROTOCOL_VERSION {
                tracing::warn!(%device_id, protocol, "協定版本不符，拒絕連線");
                let _ = out_tx.send(error_msg(
                    "protocol_mismatch",
                    format!("協定版本不符：客戶端 {protocol}，agent {PROTOCOL_VERSION}"),
                ));
                let _ = out_tx.send(Message::Close(None));
                drop(out_tx);
                let _ = writer.await;
                return;
            }
            (device_id, capabilities, role)
        }
        _ => {
            let _ = out_tx.send(error_msg("expected_hello", "第一則訊息必須是 hello"));
            let _ = out_tx.send(Message::Close(None));
            drop(out_tx);
            let _ = writer.await;
            return;
        }
    };
    let device_id = if device_id.is_empty() {
        uuid::Uuid::new_v4().to_string()
    } else {
        device_id
    };
    let device_id = session.device(&device_id);
    tracing::info!(%device_id, ?role, ?caps, "裝置已連線");

    // 2. welcome，之後轉送此裝置的訊息
    let conv = app.attach(&device_id, caps, session.prompt.clone());
    let mut rx = conv.subscribe();
    let _ = out_tx.send(to_text(&ServerMessage::Welcome {
        protocol: PROTOCOL_VERSION,
        session_id: conv.session_id().to_string(),
        agent_version: jobs_core::AGENT_VERSION.to_string(),
        ui: conv.snapshot(),
    }));
    conv.sync_capture();
    let forward = {
        let session = session.clone();
        let out_tx = out_tx.clone();
        let conv = conv.clone();
        tokio::spawn(async move {
            loop {
                match rx.recv().await {
                    Ok(msg) => {
                        if let ServerMessage::PlayAudio { utterance_id, .. } = &msg {
                            session.allow_audio(utterance_id);
                        }
                        if out_tx.send(to_text(&msg)).is_err() {
                            break;
                        }
                    }
                    Err(broadcast::error::RecvError::Lagged(n)) => {
                        tracing::warn!("落後 {n} 則訊息，改送最新畫面");
                        let ui = ServerMessage::Ui {
                            ui: conv.snapshot(),
                        };
                        if out_tx.send(to_text(&ui)).is_err() {
                            break;
                        }
                    }
                    Err(broadcast::error::RecvError::Closed) => break,
                }
            }
        })
    };

    // 3. 讀取迴圈
    let mut audio: Option<AudioBuf> = None;
    loop {
        let msg = tokio::select! {
            biased;
            _ = session.ended() => {
                let _ = out_tx.send(error_msg("session_expired","登入已失效"));
                let _ = out_tx.send(Message::Close(None));
                break;
            }
            m = stream.next() => m,
            _ = app.shutdown.cancelled() => {
                let _ = out_tx.send(Message::Close(None));
                break;
            }
        };
        let Some(Ok(msg)) = msg else { break };
        match msg {
            Message::Text(t) => match serde_json::from_str::<ClientMessage>(t.as_str()) {
                Ok(m) => handle_message(&conv, &out_tx, &mut audio, m),
                Err(e) => {
                    let _ = out_tx.send(error_msg("bad_message", format!("無法解析訊息：{e}")));
                }
            },
            Message::Binary(b) => match audio.as_mut() {
                Some(buf) => {
                    if buf.pcm.len() + b.len() <= buf.max_bytes {
                        buf.pcm.extend_from_slice(&b);
                    }
                }
                None => tracing::debug!(%device_id, "收到不在 audio stream 內的二進位資料，忽略"),
            },
            Message::Close(_) => break,
            _ => {}
        }
    }

    forward.abort();
    app.detach(&device_id);
    tracing::info!(%device_id, "裝置已斷線");
    drop(out_tx);
    let _ = writer.await;
}

fn handle_message(
    conv: &Conversation,
    out: &mpsc::UnboundedSender<Message>,
    audio: &mut Option<AudioBuf>,
    msg: ClientMessage,
) {
    match msg {
        ClientMessage::Hello { .. } => {
            let _ = out.send(error_msg("duplicate_hello", "已經完成握手"));
        }
        ClientMessage::Ping { t } => {
            let _ = out.send(to_text(&ServerMessage::Pong { t }));
        }
        ClientMessage::UserText { text } => conv.user_text(text),
        ClientMessage::UiAction {
            action,
            request_id,
            app_id,
        } => conv.ui_action(action, request_id, app_id),
        ClientMessage::AudioStart {
            stream_id,
            sample_rate,
            channels,
            ..
        } => {
            let sample_rate = if sample_rate == 0 { 16000 } else { sample_rate };
            let channels = channels.max(1);
            *audio = Some(AudioBuf {
                stream_id,
                sample_rate,
                channels,
                pcm: Vec::new(),
                max_bytes: sample_rate as usize * channels as usize * 2 * MAX_AUDIO_SECONDS,
            });
        }
        ClientMessage::AudioEnd { stream_id, reason } => match audio.take() {
            Some(buf) if buf.stream_id == stream_id => {
                tracing::debug!(bytes = buf.pcm.len(), ?reason, "語音結束");
                conv.audio(AudioClip {
                    pcm: buf.pcm,
                    sample_rate: buf.sample_rate,
                    channels: buf.channels,
                });
            }
            other => {
                *audio = other;
                let _ = out.send(error_msg(
                    "unknown_stream",
                    format!("沒有進行中的 stream：{stream_id}"),
                ));
            }
        },
        ClientMessage::PlaybackDone { utterance_id } => conv.playback_done(&utterance_id),
    }
}
