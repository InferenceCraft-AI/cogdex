use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

use serde::Serialize;
use tauri::{AppHandle, State};

use crate::backend::BackendState;

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AppLocation {
    /// Running from a disk image, Downloads, or the read-only copy macOS makes
    /// for apps opened from there. Expiry reminders and updates need a fixed home.
    pub needs_move: bool,
}

pub fn bundle_path() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    // Cogdex.app/Contents/MacOS/cogdex
    let bundle = exe.parent()?.parent()?.parent()?.to_path_buf();
    (bundle.extension()? == "app").then_some(bundle)
}

pub fn home() -> PathBuf {
    PathBuf::from(std::env::var("HOME").unwrap_or_default())
}

pub fn in_applications(bundle: &Path) -> bool {
    bundle.starts_with("/Applications") || bundle.starts_with(home().join("Applications"))
}

#[tauri::command]
pub fn app_location() -> AppLocation {
    if cfg!(debug_assertions) {
        return AppLocation { needs_move: false };
    }
    AppLocation {
        needs_move: bundle_path().is_some_and(|b| !in_applications(&b)),
    }
}

fn run(cmd: &str, args: &[&str]) -> Result<(), String> {
    let status = Command::new(cmd).args(args).status().map_err(|e| e.to_string())?;
    if status.success() {
        Ok(())
    } else {
        Err(format!("{cmd} failed"))
    }
}

fn writable(dir: &Path) -> bool {
    let probe = dir.join(".cogdex-write-test");
    let ok = std::fs::write(&probe, b"").is_ok();
    let _ = std::fs::remove_file(probe);
    ok
}

/// Copy this app into Applications, open the copy, and quit. An older Cogdex
/// already there goes to the Trash rather than being merged into.
#[tauri::command]
pub fn move_to_applications(app: AppHandle, state: State<'_, BackendState>) -> Result<(), String> {
    const FAILED: &str =
        "Couldn't move Cogdex. In Finder, drag Cogdex into Applications, then open it from there.";
    let src = bundle_path().ok_or(FAILED)?;
    let user_apps = home().join("Applications");
    let dir = if writable(Path::new("/Applications")) {
        PathBuf::from("/Applications")
    } else {
        let _ = std::fs::create_dir_all(&user_apps);
        user_apps
    };
    let dest = dir.join("Cogdex.app");

    if dest.exists() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let trashed = home().join(format!(".Trash/Cogdex {stamp}.app"));
        std::fs::rename(&dest, trashed).map_err(|_| FAILED)?;
    }

    let src_s = src.to_string_lossy().to_string();
    let dest_s = dest.to_string_lossy().to_string();
    run("ditto", &[&src_s, &dest_s]).map_err(|_| FAILED)?;
    // The user already chose to open this copy. Without this, the moved app is
    // still quarantined and macOS runs it from a temporary location again.
    let _ = run("xattr", &["-dr", "com.apple.quarantine", &dest_s]);

    state.shutdown();
    run("open", &["-n", &dest_s]).map_err(|_| FAILED)?;
    app.exit(0);
    Ok(())
}
