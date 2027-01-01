use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{AppHandle, Manager, State};

use crate::diagnostics::log_stdio;

const DEFAULT_BASE: &str = "http://127.0.0.1:8742";
const HEALTH_PATH: &str = "/health";

/// The installed app runs only the engine it downloaded, on a port of its own, so
/// that it and an Ollama the user installed never meet. `tauri dev` uses the
/// developer's Ollama, as the README says.
const OWN_ENGINE: bool = !cfg!(debug_assertions);
pub const ENGINE_BASE: &str = if OWN_ENGINE {
    "http://127.0.0.1:8743"
} else {
    "http://127.0.0.1:11434"
};

#[derive(Default)]
pub struct BackendState {
    child: Mutex<Option<Child>>,
    engine: Mutex<Option<Child>>,
    token: Mutex<Option<String>>,
}

impl BackendState {
    pub fn shutdown(&self) {
        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut child) = guard.take() {
                terminate_process_group(&mut child);
                stop_own_engine();
            }
        }
        if let Ok(mut guard) = self.engine.lock() {
            if let Some(mut child) = guard.take() {
                terminate_process_group(&mut child);
            }
        }
    }
}

/// The backend starts the engine during setup, and is killed before it can stop it
/// when the user quits while something is downloading or being read.
pub fn stop_own_engine() {
    if !OWN_ENGINE {
        return;
    }
    if let Some(binary) = managed_engine_binary() {
        stop_command(&binary, " serve$");
    }
}

/// Stop a program by its full path, so nothing else with the same name is touched.
pub fn stop_command(binary: &Path, arguments: &str) {
    let _ = Command::new("pkill")
        .args(["-TERM", "-f", &command_pattern(binary, arguments)])
        .status();
}

fn command_pattern(binary: &Path, arguments: &str) -> String {
    let mut pattern = String::from("^");
    for c in binary.to_string_lossy().chars() {
        if c.is_ascii_punctuation() && c != '/' && c != '_' && c != '-' {
            pattern.push('\\');
        }
        pattern.push(c);
    }
    pattern + arguments
}

/// SIGTERM the child's process group, wait ~3s, then SIGKILL. The backend is
/// spawned with `process_group(0)` so this also stops uvicorn's children.
fn terminate_process_group(child: &mut Child) {
    #[cfg(unix)]
    {
        let pid = child.id() as i32;
        unsafe {
            libc::killpg(pid, libc::SIGTERM);
        }
        let deadline = Instant::now() + Duration::from_secs(3);
        loop {
            match child.try_wait() {
                Ok(Some(_)) => return,
                Ok(None) if Instant::now() < deadline => {
                    thread::sleep(Duration::from_millis(100));
                }
                _ => break,
            }
        }
        unsafe {
            libc::killpg(pid, libc::SIGKILL);
        }
        let _ = child.wait();
    }
    #[cfg(not(unix))]
    {
        let _ = child.kill();
        let _ = child.wait();
    }
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BackendInfo {
    pub base_url: String,
    pub token: Option<String>,
    pub started_by_app: bool,
    pub healthy: bool,
    pub message: String,
}

fn ollama_ok() -> bool {
    ureq::get(&format!("{ENGINE_BASE}/api/tags"))
        .timeout(Duration::from_secs(2))
        .call()
        .map(|r| r.status() == 200)
        .unwrap_or(false)
}

fn cogdex_data_dir() -> PathBuf {
    PathBuf::from(dirs_home()).join("Library/Application Support/Cogdex")
}

fn find_ollama_file(dir: &Path) -> Option<PathBuf> {
    let direct = dir.join("ollama");
    if direct.is_file() {
        return Some(direct);
    }
    let nested = dir.join("bin").join("ollama");
    if nested.is_file() {
        return Some(nested);
    }
    let entries = std::fs::read_dir(dir).ok()?;
    for entry in entries.flatten() {
        let path = entry.path();
        if path.is_dir() {
            if let Some(found) = find_ollama_file(&path) {
                return Some(found);
            }
        }
    }
    None
}

fn managed_engine_binary() -> Option<PathBuf> {
    let root = cogdex_data_dir().join("engine");
    if root.is_dir() {
        find_ollama_file(&root)
    } else {
        None
    }
}

fn system_engine_binary() -> Option<PathBuf> {
    if OWN_ENGINE {
        return None;
    }
    for candidate in [
        format!("{}/.local/bin/ollama", dirs_home()),
        "/opt/homebrew/bin/ollama".to_string(),
        "/usr/local/bin/ollama".to_string(),
        "/Applications/Ollama.app/Contents/Resources/ollama".to_string(),
    ] {
        let path = PathBuf::from(candidate);
        if path.is_file() {
            return Some(path);
        }
    }
    None
}

fn start_engine_binary(binary: &Path) -> Option<Child> {
    let models = cogdex_data_dir().join("models");
    let _ = std::fs::create_dir_all(&models);
    let (out, err) = log_stdio("engine");
    let mut cmd = Command::new(binary);
    if OWN_ENGINE {
        // Set for the user's own Ollama, not for this one.
        for (name, _) in std::env::vars_os() {
            if name.to_string_lossy().starts_with("OLLAMA_") {
                cmd.env_remove(name);
            }
        }
        // Otherwise it asks ollama.com for suggested models every few hours.
        cmd.env("OLLAMA_NO_CLOUD", "1");
    }
    cmd.arg("serve")
        .current_dir(binary.parent().unwrap_or(binary))
        .env("OLLAMA_MODELS", &models)
        .env("OLLAMA_HOST", ENGINE_BASE.trim_start_matches("http://"))
        .stdout(out)
        .stderr(err);
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    cmd.spawn().ok()
}

fn ensure_ollama(state: &BackendState) {
    if ollama_ok() {
        return;
    }
    // Never download here — that blocks first paint. Python /setup/prepare
    // fetches the archive. Rust only starts a binary already on disk.
    if let Some(binary) = managed_engine_binary().or_else(system_engine_binary) {
        if let Some(child) = start_engine_binary(&binary) {
            if let Ok(mut guard) = state.engine.lock() {
                *guard = Some(child);
            }
        }
        for _ in 0..30 {
            if ollama_ok() {
                return;
            }
            thread::sleep(Duration::from_millis(500));
        }
        return;
    }
    if !OWN_ENGINE && Path::new("/Applications/Ollama.app").is_dir() {
        let _ = Command::new("open").args(["-a", "Ollama"]).spawn();
        for _ in 0..30 {
            if ollama_ok() {
                return;
            }
            thread::sleep(Duration::from_millis(500));
        }
    }
}

fn health_ok(base_url: &str) -> bool {
    let url = format!("{base_url}{HEALTH_PATH}");
    ureq::get(&url)
        .timeout(Duration::from_secs(2))
        .call()
        .map(|r| r.status() == 200)
        .unwrap_or(false)
}

fn generate_token() -> String {
    let mut bytes = [0u8; 32];
    getrandom::getrandom(&mut bytes).expect("rng");
    // URL-safe base64 without padding (same spirit as secrets.token_urlsafe).
    const TABLE: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut out = String::with_capacity(43);
    for chunk in bytes.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = chunk.get(1).copied().unwrap_or(0) as u32;
        let b2 = chunk.get(2).copied().unwrap_or(0) as u32;
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((n >> 18) & 63) as usize] as char);
        out.push(TABLE[((n >> 12) & 63) as usize] as char);
        if chunk.len() > 1 {
            out.push(TABLE[((n >> 6) & 63) as usize] as char);
        }
        if chunk.len() > 2 {
            out.push(TABLE[(n & 63) as usize] as char);
        }
    }
    out
}

fn find_repo_root() -> Option<PathBuf> {
    let mut candidates = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd);
    }
    // desktop/src-tauri → repo root
    let mut manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    candidates.push(manifest.clone());
    if manifest.pop() {
        candidates.push(manifest.clone()); // desktop/
        if manifest.pop() {
            candidates.push(manifest); // repo
        }
    }

    for start in candidates {
        let mut dir = start;
        for _ in 0..8 {
            if dir.join("pyproject.toml").is_file() && dir.join("src/cogdex").is_dir() {
                return Some(dir);
            }
            if !dir.pop() {
                break;
            }
        }
    }
    None
}

fn which_uv() -> Option<PathBuf> {
    if let Ok(path) = std::env::var("UV") {
        let p = PathBuf::from(path);
        if p.is_file() {
            return Some(p);
        }
    }
    // Common install locations on macOS.
    for candidate in [
        "/opt/homebrew/bin/uv",
        "/usr/local/bin/uv",
        &format!("{}/.local/bin/uv", dirs_home()),
        &format!("{}/.cargo/bin/uv", dirs_home()),
    ] {
        let p = PathBuf::from(candidate);
        if p.is_file() {
            return Some(p);
        }
    }
    Command::new("which").arg("uv").output().ok().and_then(|o| {
        if o.status.success() {
            let s = String::from_utf8_lossy(&o.stdout).trim().to_string();
            if s.is_empty() {
                None
            } else {
                Some(PathBuf::from(s))
            }
        } else {
            None
        }
    })
}

fn dirs_home() -> String {
    std::env::var("HOME").unwrap_or_else(|_| "/Users".into())
}

fn bundled_python(app: &AppHandle) -> Option<PathBuf> {
    let mut candidates = Vec::new();
    if let Ok(dir) = app.path().resource_dir() {
        candidates.push(dir.join("python/bin/python3"));
    }
    // After `scripts/build_backend.sh`, the interpreter also sits next to Cargo.toml.
    candidates.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources/python/bin/python3"));
    candidates.into_iter().find(|path| path.is_file())
}

fn apply_process_group(cmd: &mut Command) {
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
}

/// Tell the backend which engine to use. A developer's own settings are left alone.
fn apply_engine(cmd: &mut Command) {
    if OWN_ENGINE {
        cmd.env("COGDEX_OLLAMA_BASE_URL", ENGINE_BASE)
            .env("COGDEX_OWN_ENGINE", "true");
    }
}

fn spawn_bundled(python: &Path, token: &str, port: u16) -> Result<Child, String> {
    let data = cogdex_data_dir();
    let _ = std::fs::create_dir_all(&data);
    let (out, err) = log_stdio("backend");
    let mut cmd = Command::new(python);
    cmd.current_dir(&data)
        .env("COGDEX_API_TOKEN", token)
        .env("PYTHONNOUSERSITE", "1")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .env("PYTHONUNBUFFERED", "1")
        .args(["-m", "cogdex.cli", "serve", "--port", &port.to_string()])
        .stdout(out)
        .stderr(err);
    apply_engine(&mut cmd);
    apply_process_group(&mut cmd);
    cmd.spawn()
        .map_err(|_| "Cogdex couldn't start. Quit the app and open it again.".to_string())
}

fn spawn_dev(repo: &Path, token: &str, port: u16) -> Result<Child, String> {
    let uv = which_uv().ok_or_else(|| {
        "Cogdex couldn't finish installing. Quit the app and open it again.".to_string()
    })?;

    let (out, err) = log_stdio("backend");
    let mut cmd = Command::new(uv);
    cmd.current_dir(repo)
        .env("COGDEX_API_TOKEN", token)
        .env("PYTHONUNBUFFERED", "1")
        .args(["run", "cogdex", "serve", "--port", &port.to_string()])
        .stdout(out)
        .stderr(err);
    apply_engine(&mut cmd);
    apply_process_group(&mut cmd);
    cmd.spawn()
        .map_err(|_| "Cogdex couldn't start. Quit the app and open it again.".to_string())
}

fn spawn_serve(app: &AppHandle, token: &str, base_url: &str) -> Result<Child, String> {
    let port = base_url
        .rsplit(':')
        .next()
        .and_then(|p| p.parse::<u16>().ok())
        .unwrap_or(8742);

    // `tauri dev` must run the working copy. The bundled interpreter left in
    // resources/ by a packaging build holds a frozen snapshot of the backend.
    #[cfg(debug_assertions)]
    if let Some(repo) = find_repo_root() {
        return spawn_dev(&repo, token, port);
    }

    if let Some(python) = bundled_python(app) {
        return spawn_bundled(&python, token, port);
    }

    let repo = find_repo_root().ok_or_else(|| {
        "Cogdex couldn't find its files. Reinstall the app, then open it again.".to_string()
    })?;
    spawn_dev(&repo, token, port)
}

fn wait_until_healthy(base_url: &str, attempts: u32) -> bool {
    for _ in 0..attempts {
        if health_ok(base_url) {
            return true;
        }
        thread::sleep(Duration::from_millis(400));
    }
    false
}

fn token_file_path() -> PathBuf {
    PathBuf::from(dirs_home()).join("Library/Application Support/Cogdex/api_token")
}

fn read_persisted_token() -> Option<String> {
    let path = token_file_path();
    let text = std::fs::read_to_string(path).ok()?;
    let token = text.trim().to_string();
    if token.is_empty() {
        None
    } else {
        Some(token)
    }
}

/// Frontend calls this after a 401/403 to pick up a token written by `cogdex serve`.
#[tauri::command]
pub fn read_api_token() -> Option<String> {
    read_persisted_token()
}

fn write_persisted_token(token: &str) {
    let path = token_file_path();
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let _ = std::fs::write(&path, format!("{token}\n"));
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600));
    }
}

#[tauri::command]
pub fn ensure_backend(app: AppHandle, state: State<'_, BackendState>) -> Result<BackendInfo, String> {
    let base_url = std::env::var("COGDEX_API_BASE").unwrap_or_else(|_| DEFAULT_BASE.into());
    ensure_ollama(&state);

    if health_ok(&base_url) {
        let token = state
            .token
            .lock()
            .ok()
            .and_then(|g| g.clone())
            .or_else(|| {
                std::env::var("COGDEX_API_TOKEN")
                    .ok()
                    .filter(|t| !t.is_empty())
            })
            .or_else(read_persisted_token);

        return Ok(BackendInfo {
            base_url,
            token,
            started_by_app: false,
            healthy: true,
            message: "Cogdex is ready".into(),
        });
    }

    // Already spawned earlier in this session?
    if let Ok(guard) = state.child.lock() {
        if guard.is_some() {
            drop(guard);
            if wait_until_healthy(&base_url, 40) {
                let token = state.token.lock().ok().and_then(|g| g.clone());
                return Ok(BackendInfo {
                    base_url,
                    token,
                    started_by_app: true,
                    healthy: true,
                    message: "Cogdex is ready".into(),
                });
            }
        }
    }

    let token = generate_token();
    write_persisted_token(&token);
    let child = spawn_serve(&app, &token, &base_url)?;

    {
        let mut child_guard = state.child.lock().map_err(|e| e.to_string())?;
        *child_guard = Some(child);
        let mut token_guard = state.token.lock().map_err(|e| e.to_string())?;
        *token_guard = Some(token.clone());
    }

    if !wait_until_healthy(&base_url, 50) {
        state.shutdown();
        return Err("Cogdex couldn't start. Quit the app and open it again.".into());
    }

    Ok(BackendInfo {
        base_url,
        token: Some(token),
        started_by_app: true,
        healthy: true,
        message: "Cogdex is ready".into(),
    })
}

#[cfg(test)]
mod tests {
    use super::command_pattern;
    use std::path::Path;

    #[test]
    fn only_the_engine_in_cogdexs_folder_is_stopped() {
        let binary = Path::new("/Users/sam.a/Library/Application Support/Cogdex/engine/ollama");
        assert_eq!(
            command_pattern(binary, " serve$"),
            "^/Users/sam\\.a/Library/Application Support/Cogdex/engine/ollama serve$"
        );
    }
}
