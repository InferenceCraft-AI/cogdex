// Prevents additional console window on Windows in release, DO NOT REMOVE!!
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    // Background expiry agent: `Cogdex --notify <title> <body>` posts as this
    // app so Notification Center shows the Cogdex icon, not Script Editor.
    if let Some((title, body)) = notify_args() {
        #[cfg(target_os = "macos")]
        post_macos_notification(&title, &body);
        #[cfg(not(target_os = "macos"))]
        let _ = (title, body);
        return;
    }
    cogdex_lib::run()
}

fn notify_args() -> Option<(String, String)> {
    let mut args = std::env::args().skip(1);
    if args.next().as_deref() != Some("--notify") {
        return None;
    }
    let title = args.next()?;
    let body = args.next().unwrap_or_default();
    Some((title, body))
}

#[cfg(target_os = "macos")]
fn post_macos_notification(title: &str, body: &str) {
    // Force attribution to Cogdex even when Launch Services is slow to resolve
    // the running binary's bundle id.
    let _ = mac_notification_sys::set_application("com.cogdex.app");
    let _ = mac_notification_sys::send_notification(title, None, body, None);
    // Delivery is async; exit too fast and the banner never appears.
    std::thread::sleep(std::time::Duration::from_millis(500));
}
