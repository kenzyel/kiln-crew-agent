use rand::RngCore;
use serde::Serialize;
use std::env;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

#[derive(Clone, Serialize, Debug)]
#[serde(rename_all = "camelCase")]
pub struct BackendConfig {
    pub base_url: String,
    pub token: String,
}

#[cfg(windows)]
struct WinJobHandle(windows_sys::Win32::Foundation::HANDLE);

#[cfg(windows)]
unsafe impl Send for WinJobHandle {}

#[cfg(windows)]
impl Drop for WinJobHandle {
    fn drop(&mut self) {
        if !self.0.is_null() {
            unsafe {
                windows_sys::Win32::Foundation::CloseHandle(self.0);
            }
        }
    }
}

pub struct BackendManager {
    config: BackendConfig,
    child: Mutex<Option<Child>>,
    #[cfg(windows)]
    job: Mutex<Option<WinJobHandle>>,
}

pub fn pick_free_loopback_port() -> std::io::Result<u16> {
    let listener = TcpListener::bind("127.0.0.1:0")?;
    Ok(listener.local_addr()?.port())
}

pub fn generate_api_token() -> String {
    let mut bytes = [0u8; 32];
    rand::thread_rng().fill_bytes(&mut bytes);
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn wait_for_health(port: u16, timeout: Duration) -> bool {
    let deadline = Instant::now() + timeout;
    let addr = format!("127.0.0.1:{port}");
    while Instant::now() < deadline {
        if let Ok(mut stream) = TcpStream::connect_timeout(
            &addr.parse().expect("valid loopback addr"),
            Duration::from_millis(150),
        ) {
            let _ = stream.set_read_timeout(Some(Duration::from_millis(200)));
            let req = format!(
                "GET /api/v1/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
            );
            if stream.write_all(req.as_bytes()).is_ok() {
                let mut buf = [0u8; 256];
                if let Ok(n) = stream.read(&mut buf) {
                    let resp = String::from_utf8_lossy(&buf[..n]);
                    if resp.contains("200 OK") {
                        return true;
                    }
                }
            }
        }
        thread::sleep(Duration::from_millis(100));
    }
    false
}

fn resolve_backend_dir() -> PathBuf {
    if let Ok(explicit) = env::var("KILN_BACKEND_DIR") {
        return PathBuf::from(explicit);
    }
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    manifest_dir
        .parent()
        .and_then(|p| p.parent())
        .and_then(|p| p.parent())
        .map(|repo| repo.join("backend"))
        .unwrap_or_else(|| PathBuf::from("backend"))
}

#[cfg(windows)]
fn attach_kill_on_close_job(child: &Child) -> Result<WinJobHandle, String> {
    use std::mem::size_of;
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Foundation::{CloseHandle, GetLastError};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return Err(format!("CreateJobObjectW failed (err={})", GetLastError()));
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let ok = SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        );
        if ok == 0 {
            let err = GetLastError();
            CloseHandle(job);
            return Err(format!("SetInformationJobObject failed (err={err})"));
        }
        let assigned = AssignProcessToJobObject(job, child.as_raw_handle() as _);
        if assigned == 0 {
            let err = GetLastError();
            CloseHandle(job);
            return Err(format!("AssignProcessToJobObject failed (err={err})"));
        }
        Ok(WinJobHandle(job))
    }
}

impl BackendManager {
    pub fn start() -> Result<Self, Box<dyn std::error::Error>> {
        if let Ok(external_url) = env::var("KILN_EXTERNAL_BACKEND_URL") {
            let token = env::var("KILN_API_TOKEN").unwrap_or_else(|_| "dev-kiln-token".to_string());
            return Ok(Self {
                config: BackendConfig {
                    base_url: external_url.trim_end_matches('/').to_string(),
                    token,
                },
                child: Mutex::new(None),
                #[cfg(windows)]
                job: Mutex::new(None),
            });
        }

        let port = match env::var("KILN_BACKEND_PORT")
            .ok()
            .and_then(|v| v.parse::<u16>().ok())
        {
            Some(p) => p,
            None => pick_free_loopback_port()?,
        };
        let token = generate_api_token();
        let packaged = env::current_exe()?.with_file_name("kiln-runtime");
        let (backend_dir, mut command) = if packaged.join("python.exe").is_file() {
            let mut python = Command::new(packaged.join("python.exe"));
            python.args(["-E", "-s", "-B", "-m", "uvicorn"]);
            (packaged, python)
        } else {
            let mut uv = Command::new("uv");
            uv.args(["run", "uvicorn"]);
            (resolve_backend_dir(), uv)
        };
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command
            .args([
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                &port.to_string(),
            ])
            .current_dir(backend_dir)
            .env("KILN_API_HOST", "127.0.0.1")
            .env("KILN_API_PORT", port.to_string())
            .env("KILN_API_TOKEN", &token)
            .stdout(Stdio::inherit())
            .stderr(Stdio::inherit())
            .spawn()?;

        #[cfg(windows)]
        let job = match attach_kill_on_close_job(&child) {
            Ok(handle) => Some(handle),
            Err(err) => {
                eprintln!("kiln-desktop: warning: {err}");
                None
            }
        };

        if !wait_for_health(port, Duration::from_secs(120)) {
            let _ = child.kill();
            let _ = child.wait();
            return Err(std::io::Error::new(std::io::ErrorKind::TimedOut,
                "Kiln backend failed to start").into());
        }

        Ok(Self {
            config: BackendConfig {
                base_url: format!("http://127.0.0.1:{port}"),
                token,
            },
            child: Mutex::new(Some(child)),
            #[cfg(windows)]
            job: Mutex::new(job),
        })
    }

    pub fn config(&self) -> BackendConfig {
        self.config.clone()
    }

    pub fn stop(&self) {
        #[cfg(windows)]
        if let Ok(mut job_guard) = self.job.lock() {
            // Closing the Job Object handle terminates the entire process tree cleanly.
            drop(job_guard.take());
        }
        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut child) = guard.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_pick_free_loopback_port_and_generate_token() {
        let port = pick_free_loopback_port().expect("should bind free loopback port");
        assert!(port > 0);

        let t1 = generate_api_token();
        let t2 = generate_api_token();
        assert_eq!(t1.len(), 64);
        assert!(t1.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(t1, t2);
    }
}
