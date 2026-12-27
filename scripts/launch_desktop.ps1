# OmniScribe Studio - One-Click Windows Desktop Launcher
$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path "$PSScriptRoot\.."
Set-Location $RepoRoot

Write-Host "Starting OmniScribe Studio (DaoForge v0.3.1)..." -ForegroundColor Cyan

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created default .env configuration." -ForegroundColor DarkGray
}

# Start FastAPI Core Gateway (Zero-Docker SQLite Lite fallback works automatically)
$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($uv) {
    $backend = Start-Process -FilePath "uv" `
        -ArgumentList "run","uvicorn","core_gateway.main:app","--host","127.0.0.1","--port","8000" `
        -PassThru -WindowStyle Minimized
    Write-Host "Backend gateway launched on http://127.0.0.1:8000 (PID $($backend.Id))" -ForegroundColor Green
} else {
    Write-Warning "Astral 'uv' not found on PATH. Install it from https://docs.astral.sh/uv/ or run the packaged .exe installer."
}

Start-Sleep -Seconds 2

# Open browser or bundled desktop app if built
$ExePath = Get-ChildItem -Path "$RepoRoot\frontend-angular\src-tauri\target\release" -Filter "*.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($ExePath) {
    Start-Process $ExePath.FullName
} else {
    Set-Location "$RepoRoot\frontend-angular"
    if (-not (Test-Path "node_modules")) {
        npm ci
    }
    Start-Process "http://localhost:4200"
    npm run start
}
