use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use tauri::{Manager, RunEvent};

struct EngineProcess(Mutex<Option<Child>>);

const ENGINE_HOST: &str = "127.0.0.1";
const ENGINE_PORT: u16 = 8765;

fn engine_token() -> String {
    std::env::var("LOOMARK_TOKEN").unwrap_or_else(|_| {
        use std::time::{SystemTime, UNIX_EPOCH};
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        format!("lm_{nanos}_{}", std::process::id())
    })
}

fn sidecar_exe_name() -> &'static str {
    if cfg!(windows) {
        "loomark-engine.exe"
    } else {
        "loomark-engine"
    }
}

fn find_sidecar(starts: &[PathBuf]) -> Option<PathBuf> {
    let exe_name = sidecar_exe_name();
    for start in starts {
        let candidates = [
            start.join(exe_name),
            start.join("loomark-engine").join(exe_name),
            start.join("sidecars").join("loomark-engine").join(exe_name),
        ];
        for c in candidates {
            if c.is_file() {
                return Some(c);
            }
        }
        let mut cur = start.clone();
        for _ in 0..6 {
            let nested = cur.join("sidecars").join("loomark-engine").join(exe_name);
            if nested.is_file() {
                return Some(nested);
            }
            if !cur.pop() {
                break;
            }
        }
    }
    None
}

fn find_engine_root(starts: &[PathBuf]) -> Option<PathBuf> {
    for start in starts {
        let mut cur = start.clone();
        for _ in 0..8 {
            if cur.join("engine").join("main.py").exists() {
                return Some(cur);
            }
            if !cur.pop() {
                break;
            }
        }
        if start.join("engine").join("main.py").exists() {
            return Some(start.clone());
        }
    }
    None
}

fn find_python(engine_root: &Path) -> PathBuf {
    let candidates = [
        engine_root.join(".venv").join("Scripts").join("python.exe"),
        engine_root.join(".venv").join("bin").join("python"),
        engine_root.join("python").join("python.exe"),
    ];
    for c in candidates {
        if c.exists() {
            return c;
        }
    }
    if let Ok(from_env) = std::env::var("LOOMARK_PYTHON") {
        return PathBuf::from(from_env);
    }
    if cfg!(windows) {
        PathBuf::from("python")
    } else {
        PathBuf::from("python3")
    }
}

fn probe_health() -> bool {
    let addr: SocketAddr = match format!("{ENGINE_HOST}:{ENGINE_PORT}").parse() {
        Ok(a) => a,
        Err(_) => return false,
    };
    let mut stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(400)) {
        Ok(s) => s,
        Err(_) => return false,
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(800)));
    let req = format!("GET /health HTTP/1.1\r\nHost: {ENGINE_HOST}\r\nConnection: close\r\n\r\n");
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 512];
    let n = match stream.read(&mut buf) {
        Ok(n) if n > 0 => n,
        _ => return false,
    };
    let text = String::from_utf8_lossy(&buf[..n]);
    text.contains("200") && (text.contains("\"ok\"") || text.contains("Loomark"))
}

fn wait_for_health(timeout: Duration) -> bool {
    let start = Instant::now();
    while start.elapsed() < timeout {
        if probe_health() {
            return true;
        }
        thread::sleep(Duration::from_millis(300));
    }
    false
}

fn loomark_data_dir(cwd: &Path) -> PathBuf {
    if let Ok(from_env) = std::env::var("LOOMARK_DATA_DIR") {
        let trimmed = from_env.trim();
        if !trimmed.is_empty() {
            return PathBuf::from(trimmed);
        }
    }
    // Keep the same default as engine/config.py: %APPDATA%\Loomark
    if let Ok(appdata) = std::env::var("APPDATA") {
        return PathBuf::from(appdata).join("Loomark");
    }
    cwd.join("data")
}

fn apply_no_window(cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
}

fn spawn_engine(app: &tauri::AppHandle) -> Result<(), String> {
    if probe_health() {
        log::info!("Loomark engine already healthy on {ENGINE_HOST}:{ENGINE_PORT}");
        return Ok(());
    }

    let resource_dir = app.path().resource_dir().unwrap_or_else(|_| PathBuf::from("."));
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|p| p.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));
    let cwd = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let search = [resource_dir.clone(), exe_dir.clone(), cwd.clone()];

    let data_dir = loomark_data_dir(&cwd);
    let _ = std::fs::create_dir_all(&data_dir);

    let token = engine_token();
    std::env::set_var("LOOMARK_TOKEN", &token);
    std::env::set_var("LOOMARK_DATA_DIR", &data_dir);

    let mut cmd = if let Some(sidecar) = find_sidecar(&search) {
        log::info!("starting sidecar engine {}", sidecar.display());
        let workdir = sidecar.parent().unwrap_or(&exe_dir).to_path_buf();
        let mut c = Command::new(&sidecar);
        c.args(["--host", ENGINE_HOST, "--port", &ENGINE_PORT.to_string()])
            .current_dir(workdir);
        c
    } else {
        let engine_root = find_engine_root(&search)
            .ok_or_else(|| "找不到 loomark-engine 或 engine/main.py".to_string())?;
        let python = find_python(&engine_root);
        log::info!("starting python engine {:?} in {}", python, engine_root.display());
        let mut c = Command::new(&python);
        c.args([
            "-m",
            "engine.main",
            "--host",
            ENGINE_HOST,
            "--port",
            &ENGINE_PORT.to_string(),
        ])
        .current_dir(&engine_root)
        .env("PYTHONPATH", &engine_root);
        c
    };

    cmd.env("LOOMARK_TOKEN", &token)
        .env("LOOMARK_DATA_DIR", &data_dir)
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    apply_no_window(&mut cmd);

    let child = cmd
        .spawn()
        .map_err(|e| format!("启动采集引擎失败: {e}"))?;

    if let Some(state) = app.try_state::<EngineProcess>() {
        *state.0.lock().expect("engine mutex") = Some(child);
    }

    if !wait_for_health(Duration::from_secs(12)) {
        log::warn!("engine did not pass /health within 12s; UI will keep polling");
    }
    Ok(())
}

fn kill_engine(app: &tauri::AppHandle) {
    if let Some(state) = app.try_state::<EngineProcess>() {
        if let Ok(mut guard) = state.0.lock() {
            if let Some(mut child) = guard.take() {
                let pid = child.id();
                #[cfg(windows)]
                {
                    use std::os::windows::process::CommandExt;
                    const CREATE_NO_WINDOW: u32 = 0x08000000;
                    let _ = Command::new("taskkill")
                        .args(["/F", "/T", "/PID", &pid.to_string()])
                        .creation_flags(CREATE_NO_WINDOW)
                        .stdout(Stdio::null())
                        .stderr(Stdio::null())
                        .status();
                }
                #[cfg(not(windows))]
                {
                    let _ = child.kill();
                }
                let _ = child.wait();
            }
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let builder = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .manage(EngineProcess(Mutex::new(None)))
        .setup(|app| {
            if cfg!(debug_assertions) {
                app.handle().plugin(
                    tauri_plugin_log::Builder::default()
                        .level(log::LevelFilter::Info)
                        .build(),
                )?;
            }
            if let Err(err) = spawn_engine(app.handle()) {
                log::error!("Loomark engine spawn failed: {err}");
            }
            Ok(())
        });

    let app = builder
        .build(tauri::generate_context!())
        .expect("error while running tauri application");

    app.run(|handle, event| {
        if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
            kill_engine(handle);
        }
    });
}
