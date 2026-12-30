use std::fs::{self, File};
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread::sleep;
use std::time::{Duration, Instant};

use tauri::{AppHandle, Manager, Url};

/// Python first finishes a file that it is saving, which takes a while for a large network.
const TIME_TO_STOP: Duration = Duration::from_secs(90);

/// The page keeps the look and the folded panels for its address, so the port has to stay the
/// same. If something else uses it, Python picks another one. No system gives it out by itself.
const PORT: &str = "28765";

#[derive(Default)]
struct State {
    process: Option<Child>,
    stopping: bool,
}

/// The Python process that holds the network and serves the GUI.
#[derive(Default)]
pub struct Backend(Mutex<State>);

fn python(app: &AppHandle) -> Result<PathBuf, String> {
    if cfg!(debug_assertions) {
        return Ok(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../.venv/bin/python"));
    }
    let resources = app.path().resource_dir().map_err(|e| e.to_string())?;
    Ok(resources.join("python/bin/python3"))
}

fn workspace(app: &AppHandle) -> Result<PathBuf, String> {
    if let Some(folder) = std::env::args_os().nth(1) {
        return Ok(PathBuf::from(folder));
    }
    let paths = app.path();
    let parent = paths.document_dir().or_else(|_| paths.home_dir());
    let folder = parent.map_err(|e| e.to_string())?.join("PyPSA");
    fs::create_dir_all(&folder).map_err(|e| format!("Cannot create {}: {e}", folder.display()))?;
    Ok(folder)
}

impl Backend {
    /// Start Python, show the address it prints, and return when it ends.
    pub fn run(
        &self,
        app: &AppHandle,
        show: impl Fn(Url) -> Result<(), String>,
    ) -> Result<(), String> {
        let logs = app.path().app_log_dir().map_err(|e| e.to_string())?;
        fs::create_dir_all(&logs).map_err(|e| e.to_string())?;
        let log_path = logs.join("backend.log");
        let log = File::create(&log_path).map_err(|e| e.to_string())?;
        let details = format!("Details: {}", log_path.display());

        let mut command = Command::new(python(app)?);
        command
            // Without -B, Python writes into the app, which breaks its signature.
            .args(["-I", "-B", "-m", "gridduet.cli"])
            .args([
                "--no-browser",
                "--stop-with-stdin",
                "--any-port",
                "--port",
                PORT,
                "--workspace",
            ])
            .arg(workspace(app)?)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(log);

        let output = {
            let mut state = self.0.lock().unwrap();
            if state.stopping {
                return Ok(());
            }
            let mut process = command
                .spawn()
                .map_err(|e| format!("Python cannot start: {e}"))?;
            let output = process.stdout.take().unwrap();
            state.process = Some(process);
            output
        };
        for line in BufReader::new(output).lines().map_while(Result::ok) {
            if let Some(address) = line.strip_prefix("GUI:") {
                show(
                    address
                        .trim()
                        .parse()
                        .map_err(|_| "Wrong address".to_string())?,
                )?;
            }
        }
        if self.0.lock().unwrap().stopping {
            return Ok(());
        }
        Err(format!("The PyPSA process stopped. {details}"))
    }

    /// Close the input of Python, which tells it to stop, and wait for that.
    pub fn stop(&self) {
        let process = {
            let mut state = self.0.lock().unwrap();
            state.stopping = true;
            state.process.take()
        };
        let Some(mut process) = process else { return };
        drop(process.stdin.take());
        let deadline = Instant::now() + TIME_TO_STOP;
        while Instant::now() < deadline {
            if !matches!(process.try_wait(), Ok(None)) {
                return;
            }
            sleep(Duration::from_millis(50));
        }
        let _ = process.kill();
        let _ = process.wait();
    }
}
