use serde::Serialize;
use std::process::Command;

const GIB: f64 = 1024.0 * 1024.0 * 1024.0;

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SystemInfo {
    pub memory_total_gb: Option<f64>,
    pub disk_free_gb: Option<f64>,
}

fn run(cmd: &str, args: &[&str]) -> Option<String> {
    let output = Command::new(cmd).args(args).output().ok()?;
    if !output.status.success() {
        return None;
    }
    let s = String::from_utf8_lossy(&output.stdout).trim().to_string();
    if s.is_empty() {
        None
    } else {
        Some(s)
    }
}

/// Free space on the volume holding the home folder, where models and the index live.
fn disk_free_bytes() -> Option<u64> {
    let home = std::env::var("HOME").ok()?;
    let text = run("df", &["-k", &home])?;
    let row = text.lines().nth(1)?;
    let available_kb: u64 = row.split_whitespace().nth(3)?.parse().ok()?;
    Some(available_kb * 1024)
}

#[tauri::command]
pub fn system_info() -> SystemInfo {
    let memory_total = run("sysctl", &["-n", "hw.memsize"]).and_then(|s| s.parse::<u64>().ok());
    SystemInfo {
        memory_total_gb: memory_total.map(|b| b as f64 / GIB),
        disk_free_gb: disk_free_bytes().map(|b| b as f64 / GIB),
    }
}
