mod backend;

use backend::{BackendConfig, BackendManager};
use tauri::{Manager, State};

#[tauri::command]
fn get_backend_config(state: State<'_, BackendManager>) -> BackendConfig {
    state.config()
}

#[tauri::command]
async fn start_local_ollama() -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(|| {
        use std::net::TcpStream;
        use std::process::{Command, Stdio};
        use std::time::Duration;
        let address = ([127, 0, 0, 1], 11434).into();
        let ready = || TcpStream::connect_timeout(&address, Duration::from_millis(200)).is_ok();
        if ready() {
            return Ok(());
        }
        let root = std::env::var_os("LOCALAPPDATA").ok_or("LOCALAPPDATA tidak tersedia")?;
        let path = std::path::PathBuf::from(root).join("Programs/Ollama/ollama.exe");
        let mut command = Command::new(path);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command.arg("serve")
            .env("OLLAMA_HOST", "127.0.0.1:11434")
            .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
            .spawn().map_err(|_| "Periksa instalasi Ollama di Programs/Ollama")?;
        for _ in 0..60 {
            if ready() {
                std::thread::spawn(move || { let _ = child.wait(); });
                return Ok(());
            }
            if child.try_wait().map_err(|e| e.to_string())?.is_some() {
                return Err("Ollama berhenti saat startup".to_string());
            }
            std::thread::sleep(Duration::from_millis(300));
        }
        let _ = child.kill();
        let _ = child.wait();
        Err("Ollama timeout".to_string())
    }).await.map_err(|e| e.to_string())?
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            let manager = BackendManager::start()?;
            app.manage(manager);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![get_backend_config, start_local_ollama])
        .build(tauri::generate_context!())
        .expect("failed to build Kiln Crew Agent")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(manager) = app_handle.try_state::<BackendManager>() {
                    manager.stop();
                }
            }
        });
}
