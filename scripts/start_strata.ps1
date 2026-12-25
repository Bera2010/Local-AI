# Starts Strata (Qwen4-35B-A3B UD-IQ4_XS) on 127.0.0.1:8190 ONLY (loopback).
# Configured with lazy_load=true, idle_unload_s=600, INT8 KV, MTP on, 16K ctx, 2 GiB VRAM reserve.
$ErrorActionPreference = "Stop"

$Py = "E:\Local-AI\.venv\Scripts\python.exe"
$StrataPy = "E:\Local-AI\runtimes\strata\control\strata.py"
$Profile = "E:\Local-AI\runtimes\strata\control\strata-qwen4-35b-a3b-ud-iq4_xs.json"

if (-not (Test-Path $Profile)) {
    throw "Strata profile not found at $Profile"
}

Write-Host "Starting Strata (Qwen4-35B-A3B UD-IQ4_XS) on http://127.0.0.1:8190 ..." -ForegroundColor Cyan
& $Py $StrataPy serve --profile $Profile --host 127.0.0.1 --port 8190 --offline
