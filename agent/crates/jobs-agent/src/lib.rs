//! Ssun JOBS 本機程式（agent）：axum 伺服器、設定、受管進程監督。
//!
//! 核心邏輯在平台無關的 `jobs-core`；本 crate 只負責桌面／伺服器環境的外殼。

mod auth;
pub mod config;
pub mod server;
pub mod state;
pub mod supervisor;
pub mod ws;

pub use config::Config;
pub use server::{build_runtime, build_runtime_with, router, serve};
pub use state::AppState;
pub use supervisor::Supervisor;
