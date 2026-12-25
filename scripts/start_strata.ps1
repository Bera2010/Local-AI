# Starts Strata v0.2.42 OpenAI-compatible server on 127.0.0.1:8190 ONLY (loopback).
# Uses Qwen4-35B-A3B UD-IQ4_XS with INT8 KV cache, 16K context, direct NVMe PLE, 2 GiB VRAM reserve.
$ErrorActionPreference = "Stop"

$Py = "E:\Local-AI\.venv\Scripts\python.exe"
$StrataPy = "E:\Local-AI\runtimes\strata\control\strata.py"
$Profile = "E:\Local-AI\scripts\strata_qwen4.json"

if (-not (Test-Path $StrataPy)) {
    throw "Strata not found at $StrataPy"
}

Write-Host "Starting Strata (Qwen4-35B-A3B UD-IQ4_XS) on http://127.0.0.1:8190 ..." -ForegroundColor Cyan
& $Py $StrataPy serve --profile $Profile --host 127.0.0.1 --port 8190 --offline
