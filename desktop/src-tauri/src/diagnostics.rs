use std::fs::{File, OpenOptions};
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::time::Duration;

const MAX_LOG_BYTES: u64 = 5 * 1024 * 1024;
const BACKEND_LINES: usize = 200;
const ENGINE_LINES: usize = 60;

fn home() -> String {
    std::env::var("HOME").unwrap_or_else(|_| "/tmp".into())
}

/// Same folder as `Settings.log_dir` on the Python side.
pub fn log_dir() -> PathBuf {
    PathBuf::from(home()).join("Library/Logs/Cogdex")
}

/// Append to `<log_dir>/<name>.log`, keeping one older copy past 5 MB.
pub fn open_log(name: &str) -> Option<File> {
    let dir = log_dir();
    std::fs::create_dir_all(&dir).ok()?;
    let path = dir.join(format!("{name}.log"));
    if std::fs::metadata(&path).map(|m| m.len() > MAX_LOG_BYTES).unwrap_or(false) {
        let _ = std::fs::rename(&path, dir.join(format!("{name}.1.log")));
    }
    OpenOptions::new().create(true).append(true).open(path).ok()
}

/// stdout and stderr for a child process, both going to the named log.
pub fn log_stdio(name: &str) -> (Stdio, Stdio) {
    match open_log(name).and_then(|f| f.try_clone().ok().map(|g| (f, g))) {
        Some((out, err)) => (Stdio::from(out), Stdio::from(err)),
        None => (Stdio::null(), Stdio::null()),
    }
}

fn run(cmd: &str, args: &[&str]) -> String {
    Command::new(cmd)
        .args(args)
        .output()
        .ok()
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| "unknown".into())
}

fn tail(name: &str, lines: usize) -> String {
    let path = log_dir().join(format!("{name}.log"));
    match std::fs::read_to_string(&path) {
        Ok(text) => {
            let all: Vec<&str> = text.lines().collect();
            all[all.len().saturating_sub(lines)..].join("\n")
        }
        Err(_) => "(no log: Cogdex hasn't started this itself)".into(),
    }
}

fn reachable(url: &str) -> &'static str {
    match ureq::get(url).timeout(Duration::from_secs(2)).call() {
        Ok(r) if r.status() == 200 => "responding",
        _ => "not responding",
    }
}

/// Open a draft in Apple Mail. The system mailto handler is often Chrome,
/// which opens a blank tab and never starts a message.
#[tauri::command]
pub fn open_mailto(url: String) -> Result<(), String> {
    if !url.starts_with("mailto:") {
        return Err("Not a mail link.".into());
    }
    let status = Command::new("open")
        .args(["-a", "Mail", &url])
        .status()
        .map_err(|e| e.to_string())?;
    if status.success() {
        Ok(())
    } else {
        Err("Couldn't open Mail. Copy the report and send it to support@cogdex.app yourself.".into())
    }
}

/// Put the diagnostics report on the clipboard. Done natively because WebKit only
/// lets a page write the clipboard during the click itself, and building the
/// report takes longer than that.
#[tauri::command]
pub fn copy_diagnostics(app: tauri::AppHandle) -> Result<(), String> {
    let text = report(&app.package_info().version.to_string());
    let mut child = Command::new("pbcopy")
        .stdin(Stdio::piped())
        .spawn()
        .map_err(|e| e.to_string())?;
    child
        .stdin
        .take()
        .ok_or("no stdin")?
        .write_all(text.as_bytes())
        .map_err(|e| e.to_string())?;
    let status = child.wait().map_err(|e| e.to_string())?;
    if status.success() {
        Ok(())
    } else {
        Err("pbcopy failed".into())
    }
}

/// A plain-text report a user can paste into a message. Home folder paths are
/// shortened to `~` and the local API token is removed.
fn report(version: &str) -> String {
    let memory_gb = run("sysctl", &["-n", "hw.memsize"])
        .parse::<u64>()
        .map(|b| format!("{} GB", b / (1024 * 1024 * 1024)))
        .unwrap_or_else(|_| "unknown".into());
    let exe = std::env::current_exe()
        .map(|p| p.display().to_string())
        .unwrap_or_else(|_| "unknown".into());

    let report = format!(
        "Cogdex diagnostics\n\
         App: {version}\n\
         Running from: {exe}\n\
         macOS: {os} ({build}), {arch}\n\
         Chip: {chip}\n\
         Memory: {memory_gb}\n\
         Backend: {backend}\n\
         Engine: {engine}\n\
         \n--- backend.log (last {BACKEND_LINES} lines) ---\n{backend_log}\n\
         \n--- engine.log (last {ENGINE_LINES} lines) ---\n{engine_log}\n",
        version = version,
        os = run("sw_vers", &["-productVersion"]),
        build = run("sw_vers", &["-buildVersion"]),
        arch = std::env::consts::ARCH,
        chip = run("sysctl", &["-n", "machdep.cpu.brand_string"]),
        backend = reachable("http://127.0.0.1:8742/health"),
        engine = reachable(&format!("{}/api/version", crate::backend::ENGINE_BASE)),
        backend_log = tail("backend", BACKEND_LINES),
        engine_log = tail("engine", ENGINE_LINES),
    );
    redact(&report, &home(), crate::backend::read_api_token().as_deref())
}

fn redact(text: &str, home: &str, token: Option<&str>) -> String {
    let mut out = text.replace(home, "~");
    if let Some(token) = token.filter(|t| t.len() >= 8) {
        out = out.replace(token, "[token removed]");
    }
    out
}

#[cfg(test)]
mod tests {
    use super::{redact, report};

    #[test]
    fn report_has_system_details_and_no_home_path() {
        let text = report("0.1.0");
        assert!(text.starts_with("Cogdex diagnostics\nApp: 0.1.0\n"));
        assert!(text.contains("macOS: "));
        assert!(text.contains("--- backend.log"));
        assert!(!text.contains(&super::home()));
        println!("{text}");
    }

    #[test]
    fn redact_hides_home_and_token() {
        let text = "/Users/sam/Library/x secret-token-123 ok";
        let out = redact(text, "/Users/sam", Some("secret-token-123"));
        assert_eq!(out, "~/Library/x [token removed] ok");
    }
}
