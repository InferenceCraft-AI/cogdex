use std::fs;
use std::io;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use tauri::{AppHandle, State};

use crate::backend::{stop_command, stop_own_engine, BackendState};
use crate::location::{bundle_path, home, in_applications};

/// Everything Cogdex creates in its own folder. Named one by one, so that a file
/// somebody else put there is left alone.
const OWN_FILES: [&str; 7] = [
    "cogdex.db",
    "cogdex.db-wal",
    "cogdex.db-shm",
    "cogdex.db-journal",
    "api_token",
    "engine",
    "models",
];

/// Move the app to the Trash, delete what it saved and downloaded, and quit. The
/// user's documents, and an Ollama they installed, are not touched.
#[tauri::command(async)]
pub fn uninstall_cogdex(app: AppHandle, state: State<'_, BackendState>) -> Result<(), String> {
    const FAILED: &str =
        "Couldn't move Cogdex to the Trash, so nothing was deleted. Quit Cogdex and drag it to the Trash yourself.";
    let home = home();
    let bundle = bundle_path()
        .filter(|bundle| !cfg!(debug_assertions) && in_applications(bundle))
        .filter(|_| home.is_absolute() && home.parent().is_some())
        .ok_or(FAILED)?;

    // First, because it can be undone: if it fails, nothing has been lost.
    fs::rename(&bundle, trash_path(&home)).map_err(|_| FAILED)?;

    state.shutdown();
    // Left from an earlier Cogdex that did not quit properly.
    stop_command(
        &bundle.join("Contents/Resources/python/bin/python3"),
        " -m cogdex\\.cli serve",
    );
    stop_own_engine();
    thread::sleep(Duration::from_millis(1500));

    remove_reminders(&home, &bundle);
    let left = remove_own_files(&home);
    // WebKit writes these until the app has quit.
    remove_after_quitting(&home, &app.config().identifier);

    if left.is_empty() {
        app.exit(0);
        return Ok(());
    }
    let left: Vec<String> = left
        .iter()
        .map(|path| path.display().to_string().replace(&home.display().to_string(), "~"))
        .collect();
    Err(format!(
        "Cogdex is in the Trash, but this couldn't be deleted: {}. Quit Cogdex, then delete it in Finder.",
        left.join(", ")
    ))
}

fn trash_path(home: &Path) -> PathBuf {
    let plain = home.join(".Trash/Cogdex.app");
    if !plain.exists() {
        return plain;
    }
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    home.join(format!(".Trash/Cogdex {stamp}.app"))
}

/// The expiry reminders, unless they belong to a copy run from source.
fn remove_reminders(home: &Path, bundle: &Path) {
    let plist = home.join("Library/LaunchAgents/ai.cogdex.expiry.plist");
    let ours = fs::read_to_string(&plist)
        .is_ok_and(|text| text.contains(&format!("{}/", bundle.display())));
    if !ours {
        return;
    }
    let domain = format!("gui/{}", unsafe { libc::getuid() });
    let _ = Command::new("launchctl")
        .args(["bootout", &domain])
        .arg(&plist)
        .stderr(Stdio::null())
        .status();
    let _ = fs::remove_file(&plist);
}

/// Delete Cogdex's data, engine, models and logs. Returns what could not be deleted.
fn remove_own_files(home: &Path) -> Vec<PathBuf> {
    let data = home.join("Library/Application Support/Cogdex");
    let mut left: Vec<PathBuf> = OWN_FILES
        .iter()
        .map(|name| data.join(name))
        .chain([home.join("Library/Logs/Cogdex")])
        .filter(|path| remove(path).is_err())
        .collect();
    let _ = fs::remove_file(data.join(".DS_Store"));
    // Only when empty: anything still in it is not Cogdex's.
    let _ = fs::remove_dir(&data);
    left.retain(|path| path.exists());
    left
}

/// Delete a file or folder. A link is deleted, never what it points to.
fn remove(path: &Path) -> io::Result<()> {
    let kind = match fs::symlink_metadata(path) {
        Ok(kind) => kind,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
        Err(error) => return Err(error),
    };
    if kind.is_dir() {
        fs::remove_dir_all(path)
    } else {
        fs::remove_file(path)
    }
}

fn settings_paths(home: &Path, identifier: &str) -> Vec<PathBuf> {
    [
        format!("Library/Caches/{identifier}"),
        format!("Library/WebKit/{identifier}"),
        format!("Library/HTTPStorages/{identifier}"),
        format!("Library/Saved Application State/{identifier}.savedState"),
        format!("Library/Preferences/{identifier}.plist"),
    ]
    .iter()
    .map(|path| home.join(path))
    .collect()
}

/// A small script that waits for this app to end. Paths are passed as arguments,
/// so nothing in them is read as part of the script.
fn remove_after_quitting(home: &Path, identifier: &str) {
    if identifier.is_empty() {
        return;
    }
    const SCRIPT: &str = r#"pid=$1; id=$2; shift 2
n=0; while kill -0 "$pid" 2>/dev/null && [ $n -lt 600 ]; do sleep 0.5; n=$((n+1)); done
sleep 1; defaults delete "$id" 2>/dev/null; rm -rf -- "$@""#;
    let _ = Command::new("/bin/sh")
        .args(["-c", SCRIPT, "cogdex-uninstall"])
        .arg(std::process::id().to_string())
        .arg(identifier)
        .args(settings_paths(home, identifier))
        .current_dir("/")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .process_group(0)
        .spawn();
}

#[cfg(test)]
mod tests {
    use super::*;

    fn made_up_home(name: &str) -> PathBuf {
        let home = std::env::temp_dir().join(format!("cogdex-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&home);
        let data = home.join("Library/Application Support/Cogdex");
        for folder in ["engine/lib", "models/blobs"] {
            fs::create_dir_all(data.join(folder)).unwrap();
        }
        for file in ["cogdex.db", "cogdex.db-wal", "api_token", "engine/ollama", "models/blobs/a"] {
            fs::write(data.join(file), "x").unwrap();
        }
        for file in [
            "Library/Logs/Cogdex/backend.log",
            "Documents/Cogdex_Sync/Passport.pdf",
            ".ollama/models/theirs",
        ] {
            let path = home.join(file);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(path, "x").unwrap();
        }
        home
    }

    #[test]
    fn removes_what_cogdex_made_and_keeps_documents_and_ollama() {
        let home = made_up_home("all");
        assert!(remove_own_files(&home).is_empty());
        assert!(!home.join("Library/Application Support/Cogdex").exists());
        assert!(!home.join("Library/Logs/Cogdex").exists());
        assert!(home.join("Documents/Cogdex_Sync/Passport.pdf").exists());
        assert!(home.join(".ollama/models/theirs").exists());
        // Nothing there the second time is not a failure.
        assert!(remove_own_files(&home).is_empty());
        fs::remove_dir_all(home).unwrap();
    }

    #[test]
    fn keeps_a_file_it_did_not_make_and_what_a_link_points_to() {
        let home = made_up_home("kept");
        let data = home.join("Library/Application Support/Cogdex");
        fs::write(data.join("my notes.txt"), "x").unwrap();
        fs::remove_dir_all(data.join("models")).unwrap();
        std::os::unix::fs::symlink(home.join(".ollama/models"), data.join("models")).unwrap();
        assert!(remove_own_files(&home).is_empty());
        assert!(data.join("my notes.txt").exists());
        assert!(!data.join("models").exists() && !data.join("cogdex.db").exists());
        assert!(home.join(".ollama/models/theirs").exists());
        fs::remove_dir_all(home).unwrap();
    }

    #[test]
    fn leaves_reminders_that_belong_to_another_copy() {
        let home = made_up_home("reminders");
        let plist = home.join("Library/LaunchAgents/ai.cogdex.expiry.plist");
        fs::create_dir_all(plist.parent().unwrap()).unwrap();
        fs::write(&plist, "<string>/Users/sam/code/.venv/bin/python</string>").unwrap();
        remove_reminders(&home, Path::new("/Applications/Cogdex.app"));
        assert!(plist.exists());
        fs::remove_dir_all(home).unwrap();
    }

    #[test]
    fn an_app_already_in_the_trash_is_not_replaced() {
        let home = made_up_home("trash");
        assert_eq!(trash_path(&home), home.join(".Trash/Cogdex.app"));
        fs::create_dir_all(home.join(".Trash/Cogdex.app")).unwrap();
        assert_ne!(trash_path(&home), home.join(".Trash/Cogdex.app"));
        fs::remove_dir_all(home).unwrap();
    }
}
