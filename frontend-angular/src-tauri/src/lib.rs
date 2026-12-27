use serde::{Deserialize, Serialize};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

fn silent_command(program: &str) -> Command {
    let mut cmd = Command::new(program);
    #[cfg(target_os = "windows")]
    {
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

#[derive(Serialize)]
struct EnvironmentReport {
    os: String,
    app_version: String,
    ollama_installed: bool,
    ollama_version: String,
    docker_installed: bool,
    docker_running: bool,
    uv_installed: bool,
    backend_online: bool,
    curl_available: bool,
    detected_compose_dir: String,
}

#[derive(Serialize)]
struct ActionResult {
    ok: bool,
    message: String,
    output: String,
}

#[derive(Serialize, Deserialize)]
struct ProbedModel {
    name: String,
    size_gb: f64,
}

#[derive(Serialize)]
struct LlmProbeResult {
    reachable: bool,
    url: String,
    latency_ms: u128,
    provider: String,
    error: String,
    models: Vec<ProbedModel>,
}

#[tauri::command]
fn app_version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

fn command_exists(bin: &str) -> bool {
    let checker = if cfg!(target_os = "windows") {
        "where"
    } else {
        "which"
    };
    silent_command(checker)
        .arg(bin)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

fn tcp_reachable(addr: &str, timeout_ms: u64) -> bool {
    let parsed: Result<SocketAddr, _> = addr.parse();
    match parsed {
        Ok(sa) => TcpStream::connect_timeout(&sa, Duration::from_millis(timeout_ms)).is_ok(),
        Err(_) => false,
    }
}

fn find_dir_with_markers(explicit: Option<&str>, markers: &[&str]) -> Option<PathBuf> {
    let has_marker = |p: &Path| markers.iter().any(|m| p.join(m).exists());

    if let Some(dir) = explicit {
        let trimmed = dir.trim();
        if !trimmed.is_empty() {
            let p = PathBuf::from(trimmed);
            if has_marker(&p) {
                return Some(p);
            }
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        let mut cur: Option<&Path> = Some(cwd.as_path());
        for _ in 0..5 {
            if let Some(path) = cur {
                if has_marker(path) {
                    return Some(path.to_path_buf());
                }
                cur = path.parent();
            }
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        let mut cur: Option<&Path> = exe.parent();
        for _ in 0..5 {
            if let Some(path) = cur {
                if has_marker(path) {
                    return Some(path.to_path_buf());
                }
                cur = path.parent();
            }
        }
    }
    None
}

fn find_compose_dir(explicit: Option<&str>) -> Option<PathBuf> {
    find_dir_with_markers(explicit, &["docker-compose.yml", "compose.yml"])
}

fn find_project_dir(explicit: Option<&str>) -> Option<PathBuf> {
    find_dir_with_markers(
        explicit,
        &["pyproject.toml", "docker-compose.yml", "compose.yml"],
    )
}

#[tauri::command]
async fn detect_environment(compose_dir: Option<String>) -> EnvironmentReport {
    tauri::async_runtime::spawn_blocking(move || {
        let ollama_installed = command_exists("ollama");
        let ollama_version = if ollama_installed {
            silent_command("ollama")
                .arg("--version")
                .output()
                .ok()
                .map(|o| {
                    let s = String::from_utf8_lossy(&o.stdout);
                    let e = String::from_utf8_lossy(&o.stderr);
                    let combined = if s.trim().is_empty() { e } else { s };
                    combined.trim().to_string()
                })
                .unwrap_or_else(|| "installed".to_string())
        } else {
            String::new()
        };

        let docker_installed = command_exists("docker");
        let docker_running = if docker_installed {
            silent_command("docker")
                .args(["info", "--format", "{{.ServerVersion}}"])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status()
                .map(|s| s.success())
                .unwrap_or(false)
        } else {
            false
        };

        let curl_bin = if cfg!(target_os = "windows") {
            "curl.exe"
        } else {
            "curl"
        };

        let detected_compose_dir = find_project_dir(compose_dir.as_deref())
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_default();

        EnvironmentReport {
            os: std::env::consts::OS.to_string(),
            app_version: env!("CARGO_PKG_VERSION").to_string(),
            ollama_installed,
            ollama_version,
            docker_installed,
            docker_running,
            uv_installed: command_exists("uv"),
            backend_online: tcp_reachable("127.0.0.1:8000", 350),
            curl_available: command_exists(curl_bin),
            detected_compose_dir,
        }
    })
    .await
    .unwrap_or_else(|_| EnvironmentReport {
        os: std::env::consts::OS.to_string(),
        app_version: env!("CARGO_PKG_VERSION").to_string(),
        ollama_installed: false,
        ollama_version: String::new(),
        docker_installed: false,
        docker_running: false,
        uv_installed: false,
        backend_online: false,
        curl_available: false,
        detected_compose_dir: String::new(),
    })
}

#[tauri::command]
async fn probe_llm_endpoint(base_url: String) -> LlmProbeResult {
    tauri::async_runtime::spawn_blocking(move || {
        let mut clean = base_url.trim().trim_end_matches('/').to_string();
        for suffix in ["/api/tags", "/v1/models", "/v1"] {
            if clean.ends_with(suffix) {
                clean.truncate(clean.len() - suffix.len());
                clean = clean.trim_end_matches('/').to_string();
            }
        }
        if !clean.starts_with("http://") && !clean.starts_with("https://") {
            clean = format!("http://{clean}");
        }

        let curl_bin = if cfg!(target_os = "windows") {
            "curl.exe"
        } else {
            "curl"
        };

        let start = Instant::now();
        // 1. Try Ollama native endpoint (/api/tags)
        let ollama_tags_url = format!("{clean}/api/tags");
        if let Ok(out) = silent_command(curl_bin)
            .args(["-sS", "--max-time", "5", &ollama_tags_url])
            .output()
        {
            if out.status.success() {
                if let Ok(val) = serde_json::from_slice::<serde_json::Value>(&out.stdout) {
                    if let Some(arr) = val.get("models").and_then(|v| v.as_array()) {
                        let models = arr
                            .iter()
                            .filter_map(|m| {
                                let name = m.get("name")?.as_str()?.to_string();
                                let bytes = m.get("size").and_then(|s| s.as_f64()).unwrap_or(0.0);
                                Some(ProbedModel {
                                    name,
                                    size_gb: ((bytes / (1024.0 * 1024.0 * 1024.0)) * 100.0).round()
                                        / 100.0,
                                })
                            })
                            .collect();
                        return LlmProbeResult {
                            reachable: true,
                            url: clean,
                            latency_ms: start.elapsed().as_millis(),
                            provider: "ollama".to_string(),
                            error: String::new(),
                            models,
                        };
                    }
                }
            }
        }

        // 2. Fallback to OpenAI-compatible /v1/models (vLLM, LM Studio, llama.cpp, remote API)
        let openai_models_url = format!("{clean}/v1/models");
        let out = silent_command(curl_bin)
            .args(["-sS", "--max-time", "5", &openai_models_url])
            .output();

        match out {
            Ok(o) if o.status.success() => {
                if let Ok(val) = serde_json::from_slice::<serde_json::Value>(&o.stdout) {
                    let models = val
                        .get("data")
                        .and_then(|v| v.as_array())
                        .map(|arr| {
                            arr.iter()
                                .filter_map(|m| {
                                    let name = m.get("id")?.as_str()?.to_string();
                                    Some(ProbedModel { name, size_gb: 0.0 })
                                })
                                .collect()
                        })
                        .unwrap_or_default();
                    LlmProbeResult {
                        reachable: true,
                        url: clean,
                        latency_ms: start.elapsed().as_millis(),
                        provider: "openai-compatible".to_string(),
                        error: String::new(),
                        models,
                    }
                } else {
                    LlmProbeResult {
                        reachable: false,
                        url: clean,
                        latency_ms: start.elapsed().as_millis(),
                        provider: "unknown".to_string(),
                        error: "Endpoint responded, but JSON format was unrecognized.".to_string(),
                        models: Vec::new(),
                    }
                }
            }
            Ok(o) => LlmProbeResult {
                reachable: false,
                url: clean,
                latency_ms: start.elapsed().as_millis(),
                provider: "unknown".to_string(),
                error: String::from_utf8_lossy(&o.stderr).trim().to_string(),
                models: Vec::new(),
            },
            Err(e) => LlmProbeResult {
                reachable: false,
                url: clean,
                latency_ms: start.elapsed().as_millis(),
                provider: "unknown".to_string(),
                error: format!("Unable to probe endpoint: {e}"),
                models: Vec::new(),
            },
        }
    })
    .await
    .unwrap_or_else(|e| LlmProbeResult {
        reachable: false,
        url: String::new(),
        latency_ms: 0,
        provider: "unknown".to_string(),
        error: format!("Probe worker error: {e}"),
        models: Vec::new(),
    })
}

#[tauri::command]
async fn start_docker_services(compose_dir: Option<String>) -> ActionResult {
    tauri::async_runtime::spawn_blocking(move || {
        if !command_exists("docker") {
            return ActionResult {
                ok: false,
                message: "Docker is not installed. You can keep using Local SQLite Lite Mode without Docker.".to_string(),
                output: String::new(),
            };
        }
        let Some(dir) = find_compose_dir(compose_dir.as_deref()) else {
            return ActionResult {
                ok: false,
                message: "Select the OmniScribe folder containing docker-compose.yml first.".to_string(),
                output: String::new(),
            };
        };
        match silent_command("docker")
            .args(["compose", "up", "-d"])
            .current_dir(&dir)
            .output()
        {
            Ok(out) => {
                let text = format!(
                    "{}\n{}",
                    String::from_utf8_lossy(&out.stdout),
                    String::from_utf8_lossy(&out.stderr)
                )
                .trim()
                .to_string();
                ActionResult {
                    ok: out.status.success(),
                    message: if out.status.success() {
                        format!("Docker services started from {}", dir.display())
                    } else {
                        "Docker Compose failed. Make sure Docker Desktop is running.".to_string()
                    },
                    output: text,
                }
            }
            Err(e) => ActionResult {
                ok: false,
                message: format!("Failed to invoke docker: {e}"),
                output: String::new(),
            },
        }
    })
    .await
    .unwrap_or_else(|e| ActionResult {
        ok: false,
        message: format!("Docker task failed: {e}"),
        output: String::new(),
    })
}

#[tauri::command]
async fn stop_docker_services(compose_dir: Option<String>) -> ActionResult {
    tauri::async_runtime::spawn_blocking(move || {
        let Some(dir) = find_compose_dir(compose_dir.as_deref()) else {
            return ActionResult {
                ok: false,
                message: "Select the OmniScribe folder containing docker-compose.yml first.".to_string(),
                output: String::new(),
            };
        };
        match silent_command("docker")
            .args(["compose", "down"])
            .current_dir(&dir)
            .output()
        {
            Ok(out) => ActionResult {
                ok: out.status.success(),
                message: if out.status.success() {
                    "Docker services stopped.".to_string()
                } else {
                    "Failed to stop Docker services.".to_string()
                },
                output: String::from_utf8_lossy(&out.stderr).trim().to_string(),
            },
            Err(e) => ActionResult {
                ok: false,
                message: format!("Failed to invoke docker: {e}"),
                output: String::new(),
            },
        }
    })
    .await
    .unwrap_or_else(|e| ActionResult {
        ok: false,
        message: format!("Docker stop task failed: {e}"),
        output: String::new(),
    })
}

#[tauri::command]
async fn start_local_backend(project_dir: Option<String>) -> ActionResult {
    tauri::async_runtime::spawn_blocking(move || {
        if tcp_reachable("127.0.0.1:8000", 250) {
            return ActionResult {
                ok: true,
                message: "Local backend gateway is already running on http://127.0.0.1:8000.".to_string(),
                output: String::new(),
            };
        }
        if !command_exists("uv") {
            return ActionResult {
                ok: false,
                message: "Astral 'uv' was not found. Install uv or start the backend manually on port 8000.".to_string(),
                output: String::new(),
            };
        }
        let Some(dir) = find_project_dir(project_dir.as_deref()) else {
            return ActionResult {
                ok: false,
                message: "Select your OmniScribe Studio folder containing pyproject.toml first.".to_string(),
                output: String::new(),
            };
        };
        match silent_command("uv")
            .args([
                "run",
                "uvicorn",
                "core_gateway.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ])
            .current_dir(&dir)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            Ok(_) => ActionResult {
                ok: true,
                message: format!(
                    "Starting backend gateway from {} (give it a few seconds to come online).",
                    dir.display()
                ),
                output: String::new(),
            },
            Err(e) => ActionResult {
                ok: false,
                message: format!("Failed to spawn backend: {e}"),
                output: String::new(),
            },
        }
    })
    .await
    .unwrap_or_else(|e| ActionResult {
        ok: false,
        message: format!("Backend spawn task failed: {e}"),
        output: String::new(),
    })
}

#[tauri::command]
fn install_ollama() -> ActionResult {
    if command_exists("ollama") {
        return ActionResult {
            ok: true,
            message: "Ollama is already installed on this computer.".to_string(),
            output: String::new(),
        };
    }
    #[cfg(target_os = "windows")]
    {
        if command_exists("winget") {
            match silent_command("winget")
                .args([
                    "install",
                    "--id",
                    "Ollama.Ollama",
                    "-e",
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ])
                .spawn()
            {
                Ok(_) => {
                    return ActionResult {
                        ok: true,
                        message: "Launched Ollama installer via winget. Re-check status once complete.".to_string(),
                        output: String::new(),
                    };
                }
                Err(e) => {
                    return ActionResult {
                        ok: false,
                        message: format!("Could not launch winget installer: {e}. Download from https://ollama.com/download"),
                        output: String::new(),
                    };
                }
            }
        }
    }
    #[cfg(target_os = "macos")]
    {
        if command_exists("brew") {
            match silent_command("brew").args(["install", "ollama"]).spawn() {
                Ok(_) => {
                    return ActionResult {
                        ok: true,
                        message: "Launched Ollama installation via Homebrew.".to_string(),
                        output: String::new(),
                    };
                }
                Err(e) => {
                    return ActionResult {
                        ok: false,
                        message: format!("Homebrew error: {e}. Download from https://ollama.com/download"),
                        output: String::new(),
                    };
                }
            }
        }
    }
    ActionResult {
        ok: false,
        message: "Automatic installer not available on this OS. Download Ollama directly from https://ollama.com/download".to_string(),
        output: String::new(),
    }
}

#[tauri::command]
fn pull_ollama_model_cli(model: String, host: Option<String>) -> ActionResult {
    if !command_exists("ollama") {
        return ActionResult {
            ok: false,
            message: "Ollama CLI is not installed locally. Click Install Ollama first.".to_string(),
            output: String::new(),
        };
    }
    let mut cmd = silent_command("ollama");
    cmd.args(["pull", model.trim()]);
    if let Some(h) = host {
        let trimmed = h.trim();
        if !trimmed.is_empty() {
            cmd.env("OLLAMA_HOST", trimmed);
        }
    }
    match cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn() {
        Ok(_) => ActionResult {
            ok: true,
            message: format!("Downloading '{model}' via Ollama CLI in the background."),
            output: String::new(),
        },
        Err(e) => ActionResult {
            ok: false,
            message: format!("Failed to start ollama pull: {e}"),
            output: String::new(),
        },
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .invoke_handler(tauri::generate_handler![
            app_version,
            detect_environment,
            probe_llm_endpoint,
            start_docker_services,
            stop_docker_services,
            start_local_backend,
            install_ollama,
            pull_ollama_model_cli
        ])
        .run(tauri::generate_context!())
        .expect("error while running OmniScribe Studio");
}
