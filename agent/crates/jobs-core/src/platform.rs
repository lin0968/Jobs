//! 平台資訊。

/// 目前作業系統的名稱（與 SKILL.md `platforms` 的值相同）：
/// `windows` | `linux` | `macos` | `android` | `ios` | 其他。
pub fn current_platform() -> &'static str {
    if cfg!(target_os = "windows") {
        "windows"
    } else if cfg!(target_os = "android") {
        "android"
    } else if cfg!(target_os = "ios") {
        "ios"
    } else if cfg!(target_os = "macos") {
        "macos"
    } else if cfg!(target_os = "linux") {
        "linux"
    } else {
        std::env::consts::OS
    }
}

/// 預設的直譯器對應（runtime → 執行檔）。
pub fn default_interpreters() -> std::collections::BTreeMap<String, String> {
    let python = if cfg!(target_os = "windows") {
        "python"
    } else {
        "python3"
    };
    [("python", python), ("node", "node")]
        .into_iter()
        .map(|(k, v)| (k.to_string(), v.to_string()))
        .collect()
}
