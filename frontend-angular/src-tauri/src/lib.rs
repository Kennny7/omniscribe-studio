use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

/// Bundled directly into the desktop binary so users who install only the `.exe`/`.msi`/`.dmg`
/// never have to hunt for a separate `docker-compose.yml` file.
const EMBEDDED_DOCKER_COMPOSE: &str = include_str!("../../../docker-compose.yml");

const COMPOSE_PORT_SPECS: &[(&str, &str, u16)] = &[
    ("postgres", "POSTGRES_PORT", 5432),
    ("neo4j_http", "NEO4J_HTTP_PORT", 7474),
    ("neo4j_bolt", "NEO4J_BOLT_PORT", 7687),
    ("qdrant", "QDRANT_PORT", 6333),
    ("qdrant_grpc", "QDRANT_GRPC_PORT", 6334),
    ("redis", "REDIS_PORT", 6379),
    ("flaresolverr", "FLARESOLVERR_PORT", 8191),
];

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
    ollama_running: bool,
    ollama_version: String,
    docker_installed: bool,
    docker_running: bool,
    uv_installed: bool,
    backend_online: bool,
    curl_available: bool,
    detected_compose_dir: String,
    default_compose_dir: String,
}

#[derive(Serialize)]
struct ActionResult {
    ok: bool,
    message: String,
    output: String,
    active_ports: HashMap<String, u16>,
    compose_dir: String,
}

impl ActionResult {
    fn simple(ok: bool, message: String, output: String) -> Self {
        Self {
            ok,
            message,
            output,
            active_ports: HashMap::new(),
            compose_dir: String::new(),
        }
    }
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

#[derive(Serialize)]
struct ServiceLogSnapshot {
    kind: String,
    path: String,
    content: String,
}

fn logs_dir() -> PathBuf {
    let base = app_docker_dir();
    base.parent().unwrap_or(&base).join("logs")
}

fn service_log_path(kind: &str) -> PathBuf {
    let name = if kind == "docker" {
        "docker.log"
    } else {
        "backend.log"
    };
    logs_dir().join(name)
}

fn reset_log_file(kind: &str, header: &str) -> Result<PathBuf, String> {
    let path = service_log_path(kind);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("Could not create log dir: {e}"))?;
    }
    fs::write(&path, format!("{header}\n"))
        .map_err(|e| format!("Could not initialize log file: {e}"))?;
    Ok(path)
}

fn append_log_line(path: &Path, line: &str) {
    if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(f, "{line}");
    }
}

fn spawn_streamed_to_log(kind: &str, header: String, mut cmd: Command) -> Result<PathBuf, String> {
    let log_path = reset_log_file(kind, &header)?;
    cmd.stdout(Stdio::piped()).stderr(Stdio::piped());
    let mut child = cmd
        .spawn()
        .map_err(|e| {
            append_log_line(&log_path, &format!("[OMNISCRIBE] Spawn failed: {e}"));
            format!("Failed to start process: {e}")
        })?;

    let writer_lock = Arc::new(Mutex::new(()));
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    let p_out = log_path.clone();
    let l_out = Arc::clone(&writer_lock);
    let h_out = stdout.map(|s| {
        thread::spawn(move || {
            for line in BufReader::new(s).lines().map_while(Result::ok) {
                if let Ok(_g) = l_out.lock() {
                    append_log_line(&p_out, &line);
                }
            }
        })
    });
    let p_err = log_path.clone();
    let l_err = Arc::clone(&writer_lock);
    let h_err = stderr.map(|s| {
        thread::spawn(move || {
            for line in BufReader::new(s).lines().map_while(Result::ok) {
                if let Ok(_g) = l_err.lock() {
                    append_log_line(&p_err, &line);
                }
            }
        })
    });

    let p_wait = log_path.clone();
    thread::spawn(move || {
        let status = child.wait();
        if let Some(h) = h_out {
            let _ = h.join();
        }
        if let Some(h) = h_err {
            let _ = h.join();
        }
        match status {
            Ok(s) if s.success() => {
                append_log_line(&p_wait, "[OMNISCRIBE] STATUS: DONE (exit 0)");
            }
            Ok(s) => {
                append_log_line(
                    &p_wait,
                    &format!("[OMNISCRIBE] STATUS: FAILED (exit {:?})", s.code()),
                );
            }
            Err(e) => {
                append_log_line(&p_wait, &format!("[OMNISCRIBE] STATUS: ERROR ({e})"));
            }
        }
    });

    Ok(log_path)
}

#[tauri::command]
fn read_service_log(kind: String) -> ServiceLogSnapshot {
    let path = service_log_path(&kind);
    let raw = fs::read_to_string(&path).unwrap_or_default();
    let lines: Vec<&str> = raw.lines().collect();
    let tail = if lines.len() > 220 {
        lines[lines.len() - 220..].join("\n")
    } else {
        raw
    };
    ServiceLogSnapshot {
        kind,
        path: path.to_string_lossy().to_string(),
        content: tail,
    }
}

#[tauri::command]
fn clear_service_log(kind: String) -> ActionResult {
    let path = service_log_path(&kind);
    if path.exists() {
        let _ = fs::write(&path, "");
    }
    ActionResult::simple(true, "Log cleared.".to_string(), String::new())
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

fn port_is_free(port: u16) -> bool {
    TcpListener::bind(("127.0.0.1", port)).is_ok()
        && TcpListener::bind(("0.0.0.0", port)).is_ok()
}

fn find_free_port(preferred: u16) -> u16 {
    if port_is_free(preferred) {
        return preferred;
    }
    for offset in 1..100 {
        let candidate = preferred.saturating_add(offset);
        if port_is_free(candidate) {
            return candidate;
        }
    }
    preferred
}

fn app_docker_dir() -> PathBuf {
    #[cfg(target_os = "windows")]
    {
        if let Ok(appdata) = std::env::var("LOCALAPPDATA") {
            return PathBuf::from(appdata)
                .join("OmniScribe Studio")
                .join("docker");
        }
    }
    if let Ok(home) = std::env::var("HOME") {
        #[cfg(target_os = "macos")]
        {
            return PathBuf::from(home)
                .join("Library")
                .join("Application Support")
                .join("OmniScribe Studio")
                .join("docker");
        }
        #[cfg(not(target_os = "macos"))]
        {
            return PathBuf::from(home)
                .join(".local")
                .join("share")
                .join("omniscribe-studio")
                .join("docker");
        }
    }
    std::env::temp_dir().join("omniscribe-studio-docker")
}

fn ensure_bundled_compose() -> Result<PathBuf, String> {
    let dir = app_docker_dir();
    fs::create_dir_all(&dir).map_err(|e| format!("Failed creating Docker config dir: {e}"))?;
    let compose_path = dir.join("docker-compose.yml");
    fs::write(&compose_path, EMBEDDED_DOCKER_COMPOSE)
        .map_err(|e| format!("Failed writing bundled docker-compose.yml: {e}"))?;
    Ok(dir)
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

fn parse_ollama_status() -> (bool, bool, String) {
    let installed = command_exists("ollama");
    if !installed {
        return (false, false, String::new());
    }
    let out = silent_command("ollama").arg("--version").output().ok();
    let Some(o) = out else {
        return (true, tcp_reachable("127.0.0.1:11434", 250), String::new());
    };
    let combined = format!(
        "{}\n{}",
        String::from_utf8_lossy(&o.stdout),
        String::from_utf8_lossy(&o.stderr)
    );
    let lower = combined.to_lowercase();
    let daemon_warning = lower.contains("could not connect");
    let running = !daemon_warning && tcp_reachable("127.0.0.1:11434", 250);

    // Extract clean version string without raw "Warning: could not connect..." clutter.
    let mut version = String::new();
    for line in combined.lines() {
        let t = line.trim();
        let tl = t.to_lowercase();
        if tl.contains("client version is") {
            if let Some(v) = t.split("is").nth(1) {
                version = v.trim().to_string();
                break;
            }
        } else if tl.starts_with("ollama version is") {
            if let Some(v) = t.split("is").nth(1) {
                version = v.trim().to_string();
                break;
            }
        } else if version.is_empty() && !tl.contains("warning:") && !t.is_empty() {
            version = t.to_string();
        }
    }
    (true, running, version)
}

fn docker_daemon_ready() -> bool {
    silent_command("docker")
        .args(["info", "--format", "{{.ServerVersion}}"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

fn try_launch_docker_desktop() -> bool {
    #[cfg(target_os = "windows")]
    {
        let mut candidates = vec![
            PathBuf::from(r"C:\Program Files\Docker\Docker\Docker Desktop.exe"),
        ];
        if let Ok(pf) = std::env::var("ProgramFiles") {
            candidates.push(PathBuf::from(pf).join("Docker").join("Docker").join("Docker Desktop.exe"));
        }
        if let Ok(local) = std::env::var("LOCALAPPDATA") {
            candidates.push(PathBuf::from(local).join("Docker").join("Docker Desktop.exe"));
        }
        for exe in candidates {
            if exe.exists() {
                // Intentionally allow Docker Desktop's own splash/status window to show.
                if Command::new(&exe).spawn().is_ok() {
                    return true;
                }
            }
        }
    }
    #[cfg(target_os = "macos")]
    {
        if silent_command("open")
            .args(["-a", "Docker"])
            .spawn()
            .is_ok()
        {
            return true;
        }
    }
    false
}

fn read_existing_ports(env_path: &Path) -> HashMap<String, u16> {
    let mut map = HashMap::new();
    let Ok(content) = fs::read_to_string(env_path) else {
        return map;
    };
    for line in content.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        if let Some((k, v)) = trimmed.split_once('=') {
            if let Ok(port) = v.trim().parse::<u16>() {
                map.insert(k.trim().to_string(), port);
            }
        }
    }
    map
}

fn omniscribe_containers_running() -> bool {
    silent_command("docker")
        .args(["ps", "--format", "{{.Names}}"])
        .output()
        .ok()
        .map(|o| String::from_utf8_lossy(&o.stdout).contains("omniscribe-"))
        .unwrap_or(false)
}

fn resolve_and_write_compose_ports(dir: &Path) -> (HashMap<String, u16>, Vec<String>) {
    let env_path = dir.join(".env");
    let existing = read_existing_ports(&env_path);
    let already_running = omniscribe_containers_running();
    let mut active_ports = HashMap::new();
    let mut reassigned = Vec::new();
    let mut lines = Vec::new();

    for (service_key, env_key, default_port) in COMPOSE_PORT_SPECS {
        let chosen = if already_running {
            *existing.get(*env_key).unwrap_or(default_port)
        } else {
            let preferred = *existing.get(*env_key).unwrap_or(default_port);
            let free = find_free_port(preferred);
            if free != preferred {
                reassigned.push(format!("{service_key}: {preferred} -> {free}"));
            }
            free
        };
        active_ports.insert((*service_key).to_string(), chosen);
        lines.push(format!("{env_key}={chosen}"));
    }

    // Only write managed dynamic port overrides if using app-managed dir OR creating .env.ports.
    // To avoid overwriting a user's repo `.env`, always write `.env.omniscribe-ports` and pass `--env-file`.
    let ports_file = dir.join(".env.omniscribe-ports");
    let _ = fs::write(&ports_file, lines.join("\n") + "\n");
    (active_ports, reassigned)
}

#[tauri::command]
async fn detect_environment(compose_dir: Option<String>) -> EnvironmentReport {
    tauri::async_runtime::spawn_blocking(move || {
        let (ollama_installed, ollama_running, ollama_version) = parse_ollama_status();
        let docker_installed = command_exists("docker");
        let docker_running = if docker_installed {
            docker_daemon_ready()
        } else {
            false
        };

        let curl_bin = if cfg!(target_os = "windows") {
            "curl.exe"
        } else {
            "curl"
        };

        let default_compose_dir = app_docker_dir().to_string_lossy().to_string();
        let detected_compose_dir = find_compose_dir(compose_dir.as_deref())
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_default();

        EnvironmentReport {
            os: std::env::consts::OS.to_string(),
            app_version: env!("CARGO_PKG_VERSION").to_string(),
            ollama_installed,
            ollama_running,
            ollama_version,
            docker_installed,
            docker_running,
            uv_installed: command_exists("uv"),
            backend_online: tcp_reachable("127.0.0.1:8000", 350),
            curl_available: command_exists(curl_bin),
            detected_compose_dir,
            default_compose_dir,
        }
    })
    .await
    .unwrap_or_else(|_| EnvironmentReport {
        os: std::env::consts::OS.to_string(),
        app_version: env!("CARGO_PKG_VERSION").to_string(),
        ollama_installed: false,
        ollama_running: false,
        ollama_version: String::new(),
        docker_installed: false,
        docker_running: false,
        uv_installed: false,
        backend_online: false,
        curl_available: false,
        detected_compose_dir: String::new(),
        default_compose_dir: String::new(),
    })
}

fn try_probe_ollama(curl_bin: &str, clean: &str, start: Instant) -> Option<LlmProbeResult> {
    let url = format!("{clean}/api/tags");
    let out = silent_command(curl_bin)
        .args(["-sS", "--max-time", "5", &url])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let val = serde_json::from_slice::<serde_json::Value>(&out.stdout).ok()?;
    let arr = val.get("models")?.as_array()?;
    let models = arr
        .iter()
        .filter_map(|m| {
            let name = m.get("name")?.as_str()?.to_string();
            let bytes = m.get("size").and_then(|s| s.as_f64()).unwrap_or(0.0);
            Some(ProbedModel {
                name,
                size_gb: ((bytes / (1024.0 * 1024.0 * 1024.0)) * 100.0).round() / 100.0,
            })
        })
        .collect();
    Some(LlmProbeResult {
        reachable: true,
        url: clean.to_string(),
        latency_ms: start.elapsed().as_millis(),
        provider: "ollama".to_string(),
        error: String::new(),
        models,
    })
}

fn try_probe_openai(curl_bin: &str, clean: &str, provider_label: &str, start: Instant) -> Result<LlmProbeResult, String> {
    let url = format!("{clean}/v1/models");
    let out = silent_command(curl_bin)
        .args(["-sS", "--max-time", "5", &url])
        .output()
        .map_err(|e| format!("Unable to probe endpoint: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    let val = serde_json::from_slice::<serde_json::Value>(&out.stdout)
        .map_err(|_| "Endpoint responded, but JSON format was unrecognized.".to_string())?;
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
    Ok(LlmProbeResult {
        reachable: true,
        url: format!("{clean}/v1"),
        latency_ms: start.elapsed().as_millis(),
        provider: provider_label.to_string(),
        error: String::new(),
        models,
    })
}

#[tauri::command]
async fn probe_llm_endpoint(base_url: String, server_type: Option<String>) -> LlmProbeResult {
    tauri::async_runtime::spawn_blocking(move || {
        let mode = server_type
            .unwrap_or_else(|| "auto".to_string())
            .trim()
            .to_lowercase();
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
        if mode == "ollama" {
            if let Some(ok) = try_probe_ollama(curl_bin, &clean, start) {
                return ok;
            }
            return LlmProbeResult {
                reachable: false,
                url: clean,
                latency_ms: start.elapsed().as_millis(),
                provider: "ollama".to_string(),
                error: "Ollama endpoint did not respond on /api/tags. Verify Ollama is running and listening on that host/port (do not add /v1 for Ollama).".to_string(),
                models: Vec::new(),
            };
        }

        if mode != "auto" {
            let label = match mode.as_str() {
                "vllm" => "vllm",
                "lm_studio" => "lm-studio",
                "llama_cpp" => "llama.cpp",
                _ => "openai-compatible",
            };
            return match try_probe_openai(curl_bin, &clean, label, start) {
                Ok(res) => res,
                Err(err) => LlmProbeResult {
                    reachable: false,
                    url: format!("{clean}/v1"),
                    latency_ms: start.elapsed().as_millis(),
                    provider: label.to_string(),
                    error: if err.is_empty() {
                        format!("Could not reach {label} on /v1/models.")
                    } else {
                        err
                    },
                    models: Vec::new(),
                },
            };
        }

        // Auto-detect: try Ollama first, then OpenAI-compatible /v1/models.
        if let Some(ok) = try_probe_ollama(curl_bin, &clean, start) {
            return ok;
        }
        match try_probe_openai(curl_bin, &clean, "openai-compatible", start) {
            Ok(res) => res,
            Err(err) => LlmProbeResult {
                reachable: false,
                url: clean,
                latency_ms: start.elapsed().as_millis(),
                provider: "unknown".to_string(),
                error: err,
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
            return ActionResult::simple(
                false,
                "Docker is not installed. Install Docker Desktop (https://www.docker.com/products/docker-desktop/) or continue using zero-setup Local SQLite Lite Mode.".to_string(),
                String::new(),
            );
        }

        // Use explicit folder if it contains docker-compose.yml; otherwise extract bundled copy automatically.
        let dir = match find_compose_dir(compose_dir.as_deref()) {
            Some(found) => found,
            None => match ensure_bundled_compose() {
                Ok(bundled) => bundled,
                Err(e) => return ActionResult::simple(false, e, String::new()),
            },
        };

        // If Docker Desktop daemon isn't running yet, try launching it automatically and wait briefly.
        if !docker_daemon_ready() {
            let launched = try_launch_docker_desktop();
            if launched {
                let mut ready = false;
                for _ in 0..10 {
                    thread::sleep(Duration::from_secs(2));
                    if docker_daemon_ready() {
                        ready = true;
                        break;
                    }
                }
                if !ready {
                    return ActionResult {
                        ok: false,
                        message: "Launched Docker Desktop — it is still starting up. Wait until Docker Desktop shows 'Engine running', then click Start Docker Stack again.".to_string(),
                        output: String::new(),
                        active_ports: HashMap::new(),
                        compose_dir: dir.to_string_lossy().to_string(),
                    };
                }
            } else {
                return ActionResult {
                    ok: false,
                    message: "Docker engine is not running and Docker Desktop could not be auto-launched. Start Docker Desktop manually and retry.".to_string(),
                    output: String::new(),
                    active_ports: HashMap::new(),
                    compose_dir: dir.to_string_lossy().to_string(),
                };
            }
        }

        let (active_ports, reassigned) = resolve_and_write_compose_ports(&dir);
        let env_file = dir.join(".env.omniscribe-ports");
        let port_note = if reassigned.is_empty() {
            String::new()
        } else {
            format!(" Dynamic ports remapped: {}.", reassigned.join(", "))
        };
        let mut cmd = silent_command("docker");
        cmd.args([
            "compose",
            "--env-file",
            &env_file.to_string_lossy(),
            "up",
            "-d",
        ])
        .current_dir(&dir);

        let header = format!(
            "[OMNISCRIBE] Running docker compose up -d in {}\n[OMNISCRIBE] Active ports: {:?}{}",
            dir.display(),
            active_ports,
            port_note
        );
        match spawn_streamed_to_log("docker", header, cmd) {
            Ok(_) => ActionResult {
                ok: true,
                message: format!(
                    "Starting Docker services from {} (streaming live progress below).{}",
                    dir.display(),
                    port_note
                ),
                output: String::new(),
                active_ports,
                compose_dir: dir.to_string_lossy().to_string(),
            },
            Err(e) => ActionResult::simple(false, e, String::new()),
        }
    })
    .await
    .unwrap_or_else(|e| ActionResult::simple(false, format!("Docker task failed: {e}"), String::new()))
}

#[tauri::command]
async fn stop_docker_services(compose_dir: Option<String>) -> ActionResult {
    tauri::async_runtime::spawn_blocking(move || {
        let dir = find_compose_dir(compose_dir.as_deref())
            .or_else(|| {
                let bundled = app_docker_dir();
                bundled.join("docker-compose.yml").exists().then_some(bundled)
            });
        let Some(dir) = dir else {
            return ActionResult::simple(
                false,
                "No active OmniScribe Docker stack found yet.".to_string(),
                String::new(),
            );
        };
        let env_file = dir.join(".env.omniscribe-ports");
        let mut cmd = silent_command("docker");
        cmd.arg("compose");
        if env_file.exists() {
            cmd.args(["--env-file", &env_file.to_string_lossy()]);
        }
        cmd.arg("down").current_dir(&dir);
        let header = format!("[OMNISCRIBE] Running docker compose down in {}", dir.display());
        match spawn_streamed_to_log("docker", header, cmd) {
            Ok(_) => ActionResult {
                ok: true,
                message: "Stopping Docker services (streaming live output below).".to_string(),
                output: String::new(),
                active_ports: HashMap::new(),
                compose_dir: dir.to_string_lossy().to_string(),
            },
            Err(e) => ActionResult::simple(false, e, String::new()),
        }
    })
    .await
    .unwrap_or_else(|e| ActionResult::simple(false, format!("Docker stop task failed: {e}"), String::new()))
}

#[tauri::command]
async fn start_ollama_server() -> ActionResult {
    tauri::async_runtime::spawn_blocking(move || {
        if !command_exists("ollama") {
            return ActionResult::simple(
                false,
                "Ollama is not installed yet. Click Install Ollama first.".to_string(),
                String::new(),
            );
        }
        if tcp_reachable("127.0.0.1:11434", 250) {
            return ActionResult::simple(
                true,
                "Local Ollama server is already running on http://localhost:11434.".to_string(),
                String::new(),
            );
        }
        match silent_command("ollama")
            .arg("serve")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            Ok(_) => {
                for _ in 0..8 {
                    thread::sleep(Duration::from_millis(500));
                    if tcp_reachable("127.0.0.1:11434", 250) {
                        return ActionResult::simple(
                            true,
                            "Local Ollama server started on http://localhost:11434.".to_string(),
                            String::new(),
                        );
                    }
                }
                ActionResult::simple(
                    true,
                    "Started Ollama server in the background (give it a few seconds, then click Test).".to_string(),
                    String::new(),
                )
            }
            Err(e) => ActionResult::simple(
                false,
                format!("Failed to start Ollama server: {e}"),
                String::new(),
            ),
        }
    })
    .await
    .unwrap_or_else(|e| ActionResult::simple(false, format!("Ollama start task failed: {e}"), String::new()))
}

#[tauri::command]
async fn start_local_backend(project_dir: Option<String>) -> ActionResult {
    tauri::async_runtime::spawn_blocking(move || {
        if tcp_reachable("127.0.0.1:8000", 250) {
            return ActionResult::simple(
                true,
                "Local backend gateway is already running on http://127.0.0.1:8000.".to_string(),
                String::new(),
            );
        }
        if !command_exists("uv") {
            return ActionResult::simple(
                false,
                "Astral 'uv' was not found. Install uv or run the backend gateway manually on port 8000.".to_string(),
                String::new(),
            );
        }
        let Some(dir) = find_project_dir(project_dir.as_deref()) else {
            return ActionResult::simple(
                false,
                "Select your OmniScribe Studio source folder containing pyproject.toml first.".to_string(),
                String::new(),
            );
        };
        let mut cmd = silent_command("uv");
        cmd.args([
            "run",
            "uvicorn",
            "core_gateway.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ])
        .current_dir(&dir);

        let header = format!(
            "[OMNISCRIBE] Launching backend from {}\n[OMNISCRIBE] Command: uv run uvicorn core_gateway.main:app --host 127.0.0.1 --port 8000\n[OMNISCRIBE] First import takes ~15-25s (loading LiteLLM/FastAPI/SQLAlchemy)...",
            dir.display()
        );
        match spawn_streamed_to_log("backend", header, cmd) {
            Ok(_) => ActionResult::simple(
                true,
                format!(
                    "Starting backend gateway from {} (first launch takes ~15-25s; live log below).",
                    dir.display()
                ),
                String::new(),
            ),
            Err(e) => ActionResult::simple(false, e, String::new()),
        }
    })
    .await
    .unwrap_or_else(|e| ActionResult::simple(false, format!("Backend spawn task failed: {e}"), String::new()))
}

#[tauri::command]
fn install_ollama() -> ActionResult {
    if command_exists("ollama") {
        return ActionResult::simple(
            true,
            "Ollama is already installed on this computer.".to_string(),
            String::new(),
        );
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
                    return ActionResult::simple(
                        true,
                        "Launched Ollama installer via winget. Re-check status once complete.".to_string(),
                        String::new(),
                    );
                }
                Err(e) => {
                    return ActionResult::simple(
                        false,
                        format!("Could not launch winget installer: {e}. Download from https://ollama.com/download"),
                        String::new(),
                    );
                }
            }
        }
    }
    #[cfg(target_os = "macos")]
    {
        if command_exists("brew") {
            match silent_command("brew").args(["install", "ollama"]).spawn() {
                Ok(_) => {
                    return ActionResult::simple(
                        true,
                        "Launched Ollama installation via Homebrew.".to_string(),
                        String::new(),
                    );
                }
                Err(e) => {
                    return ActionResult::simple(
                        false,
                        format!("Homebrew error: {e}. Download from https://ollama.com/download"),
                        String::new(),
                    );
                }
            }
        }
    }
    ActionResult::simple(
        false,
        "Automatic installer not available on this OS. Download Ollama directly from https://ollama.com/download".to_string(),
        String::new(),
    )
}

#[tauri::command]
fn pull_ollama_model_cli(model: String, host: Option<String>) -> ActionResult {
    if !command_exists("ollama") {
        return ActionResult::simple(
            false,
            "Ollama CLI is not installed locally. Click Install Ollama first.".to_string(),
            String::new(),
        );
    }
    let mut cmd = silent_command("ollama");
    cmd.args(["pull", model.trim()]);
    if let Some(h) = host {
        let mut trimmed = h.trim().trim_end_matches('/').to_string();
        if trimmed.ends_with("/v1") {
            trimmed.truncate(trimmed.len() - 3);
        }
        if !trimmed.is_empty() {
            cmd.env("OLLAMA_HOST", trimmed);
        }
    }
    match cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn() {
        Ok(_) => ActionResult::simple(
            true,
            format!("Downloading '{model}' via Ollama CLI in the background."),
            String::new(),
        ),
        Err(e) => ActionResult::simple(
            false,
            format!("Failed to start ollama pull: {e}"),
            String::new(),
        ),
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
            start_ollama_server,
            start_local_backend,
            read_service_log,
            clear_service_log,
            install_ollama,
            pull_ollama_model_cli
        ])
        .run(tauri::generate_context!())
        .expect("error while running OmniScribe Studio");
}
