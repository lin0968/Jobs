//! 匯出協定的 JSON Schema 到 `<repo>/protocol/schema/`（可用第一個參數覆寫輸出資料夾）。
//!
//! 用法：`cargo run -p jobs-protocol --bin export-schema [輸出資料夾]`

use std::path::PathBuf;

use jobs_protocol::{
    AuthReply, AuthRequest, Card, ClientMessage, HealthResponse, MemberSettings, ServerMessage,
    SettingsChange, UiSnapshot, WakeRequest, WakeSettings,
};
use schemars::{generate::SchemaSettings, JsonSchema};

fn schema_json<T: JsonSchema>() -> String {
    // 使用 draft-07（json-schema-to-typescript 等工具支援度最好）。
    let generator = SchemaSettings::draft07().into_generator();
    let schema = generator.into_root_schema_for::<T>();
    let mut s = serde_json::to_string_pretty(&schema).expect("序列化 schema");
    s.push('\n');
    s
}

fn main() -> std::io::Result<()> {
    let out: PathBuf = match std::env::args_os().nth(1) {
        Some(p) => PathBuf::from(p),
        None => PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../protocol/schema"),
    };
    std::fs::create_dir_all(&out)?;
    let files = [
        ("wake_settings.schema.json", schema_json::<WakeSettings>()),
        ("wake_request.schema.json", schema_json::<WakeRequest>()),
        (
            "member_settings.schema.json",
            schema_json::<MemberSettings>(),
        ),
        (
            "settings_change.schema.json",
            schema_json::<SettingsChange>(),
        ),
        ("auth_request.schema.json", schema_json::<AuthRequest>()),
        ("auth_reply.schema.json", schema_json::<AuthReply>()),
        ("client_message.schema.json", schema_json::<ClientMessage>()),
        ("server_message.schema.json", schema_json::<ServerMessage>()),
        ("ui_snapshot.schema.json", schema_json::<UiSnapshot>()),
        ("card.schema.json", schema_json::<Card>()),
        (
            "health_response.schema.json",
            schema_json::<HealthResponse>(),
        ),
    ];
    for (name, content) in files {
        let path = out.join(name);
        std::fs::write(&path, content)?;
        println!("已寫入 {}", path.display());
    }
    Ok(())
}
