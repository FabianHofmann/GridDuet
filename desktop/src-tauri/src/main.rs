mod backend;

use std::sync::OnceLock;

use backend::Backend;
use tauri::WindowEvent;
use tauri::webview::{NewWindowResponse, PermissionKind, PermissionResponse, PlatformWebview};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_opener::OpenerExt;

const UNSAVED_MARK: char = '●';

/// The address of our own server. A server on another port belongs to someone else.
static GUI: OnceLock<Url> = OnceLock::new();

fn is_internal(url: &Url) -> bool {
    url.scheme() == "tauri" || GUI.get().is_some_and(|gui| gui.origin() == url.origin())
}

fn open_in_browser(app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "http" | "https") {
        let _ = app.opener().open_url(url.as_str(), None::<&str>);
    }
}

fn open_window(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    let for_navigation = app.clone();
    let for_new_window = app.clone();
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("GridDuet")
        .inner_size(1500.0, 950.0)
        .min_inner_size(900.0, 600.0)
        .on_navigation(move |url| {
            let internal = is_internal(url);
            if !internal {
                open_in_browser(&for_navigation, url);
            }
            internal
        })
        .on_new_window(move |url, _| {
            open_in_browser(&for_new_window, &url);
            NewWindowResponse::Deny
        })
        // For the voice. Only our own page can open here, and macOS still asks the human once.
        .on_permission_request(|_, kind| match kind {
            PermissionKind::Microphone => PermissionResponse::Allow,
            _ => PermissionResponse::Default,
        })
        .on_document_title_changed(|window, title| {
            let _ = window.set_title(&title);
        })
        .build()?;
    window.with_webview(offer_microphone)?;

    let closing = window.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            if closing.title().is_ok_and(|t| t.starts_with(UNSAVED_MARK)) {
                api.prevent_close();
                ask_before_closing(&closing);
            }
        }
    });
    Ok(window)
}

/// Older versions of WebKitGTK hide the microphone from pages unless this is on.
#[cfg(target_os = "linux")]
fn offer_microphone(webview: PlatformWebview) {
    use webkit2gtk::{SettingsExt, WebViewExt};
    if let Some(settings) = webview.inner().settings() {
        settings.set_enable_media_stream(true);
    }
}

#[cfg(not(target_os = "linux"))]
fn offer_microphone(_: PlatformWebview) {}

fn ask_before_closing(window: &WebviewWindow) {
    let confirmed = window.clone();
    window
        .dialog()
        .message("The network has unsaved changes. They will be lost.")
        .title("Close without saving?")
        .kind(MessageDialogKind::Warning)
        .buttons(MessageDialogButtons::OkCancelCustom(
            "Close without saving".into(),
            "Cancel".into(),
        ))
        .parent(window)
        .show(move |close| {
            if close {
                let _ = confirmed.destroy();
            }
        });
}

fn fail(app: &AppHandle, message: String) {
    let quit = app.clone();
    app.dialog()
        .message(message)
        .title("GridDuet")
        .kind(MessageDialogKind::Error)
        .show(move |_| quit.exit(1));
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(Backend::default())
        .setup(|app| {
            let window = open_window(app.handle())?;
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let show = |url: Url| {
                    let _ = GUI.set(url.clone());
                    window.navigate(url).map_err(|e| e.to_string())
                };
                if let Err(message) = handle.state::<Backend>().run(&handle, show) {
                    fail(&handle, message);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the application cannot start")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                app.state::<Backend>().stop();
            }
        });
}
