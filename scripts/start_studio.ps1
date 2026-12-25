# Starts Local AI Studio backend (FastAPI) + Worker in separate console windows
param(
    [ValidateSet("mock", "comfyui")]
    [string]$Backend = "mock",
    [switch]$Lan
)
$ErrorActionPreference = "Stop"

$Root = "E:\Local-AI"
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$BackendDir = Join-Path $Root "backend"

if (-not (Test-Path $Py)) {
    throw "Python venv not found at $Py"
}

$env:INFERENCE_BACKEND = $Backend
$env:RUNTIME_MODE = if ($Lan) { "lan" } else { "dev" }
$TempDir = "E:\Local-AI\data\temp\studio"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir
$bindHost = "127.0.0.1"

Write-Host "Starting Worker (backend=$Backend)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$BackendDir'; `$env:INFERENCE_BACKEND='$Backend'; & '$Py' -m app.worker"

Write-Host "Starting FastAPI on http://${bindHost}:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$BackendDir'; `$env:INFERENCE_BACKEND='$Backend'; `$env:RUNTIME_MODE='$($env:RUNTIME_MODE)'; & '$Py' -m uvicorn app.main:app --host $bindHost --port 8000"
