mod backend;
mod diagnostics;
mod location;
mod system_info;
mod uninstall;

use backend::{ensure_backend, read_api_token, BackendState};
use diagnostics::{copy_diagnostics, open_mailto};
use location::{app_location, move_to_applications};
use system_info::system_info;
use tauri::Manager;
use uninstall::uninstall_cogdex;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(BackendState::default())
        .invoke_handler(tauri::generate_handler![
            app_location,
            copy_diagnostics,
            open_mailto,
            ensure_backend,
            move_to_applications,
            read_api_token,
            system_info,
            uninstall_cogdex
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            if let Some(window) = app.get_webview_window("main") {
                window.on_window_event(move |event| {
                    if let tauri::WindowEvent::Destroyed = event {
                        let state = handle.state::<BackendState>();
                        state.shutdown();
                    }
                });
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Cogdex desktop")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                app.state::<BackendState>().shutdown();
            }
        });
}
