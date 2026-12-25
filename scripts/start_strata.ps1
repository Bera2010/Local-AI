# Starts Strata (Qwen4-35B-A3B UD-IQ4_XS) on 127.0.0.1:8190 ONLY (loopback).
# Auto-selects RAM mode based on live free physical RAM:
#   >= 22 GiB free -> --resident-experts --ram-keep-gib 6 --adapt-async 1 (Fast ~85-96 tok/s)
#   <  22 GiB free -> --mmap-experts (Low-RAM safe mode: lets Windows share RAM dynamically)
param(
    [ValidateSet("auto", "fast", "lowram")]
    [string]$Mode = "auto",
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"

$Py = "E:\Local-AI\.venv\Scripts\python.exe"
$StrataPy = "E:\Local-AI\runtimes\strata\control\strata.py"
$Profile = "E:\Local-AI\runtimes\strata\control\strata-qwen4-35b-a3b-ud-iq4_xs.json"

if (-not (Test-Path $Profile)) {
    throw "Strata profile not found at $Profile"
}

$os = Get-CimInstance Win32_OperatingSystem
$freeGiB = [math]::Round(($os.FreePhysicalMemory * 1KB) / 1GB, 2)

if ($Mode -eq "auto") {
    $Mode = if ($freeGiB -ge 22.0) { "fast" } else { "lowram" }
}

Write-Host "Free physical RAM: ${freeGiB} GiB -> Strata mode: $($Mode.ToUpper())" -ForegroundColor Cyan

& $Py -c @"
import json
from pathlib import Path
p = Path(r'$Profile')
cfg = json.loads(p.read_text(encoding='utf-8'))
mode = '$Mode'
for key in ('args', 'args_written'):
    arr = cfg.get(key)
    if not isinstance(arr, list):
        continue
    cleaned = []
    i = 0
    while i < len(arr):
        if arr[i] in ('--resident-experts', '--mmap-experts'):
            i += 1
        elif arr[i] in ('--ram-keep-gib', '--adapt-async'):
            i += 2
        else:
            cleaned.append(arr[i])
            i += 1
    if mode == 'fast':
        cleaned += ['--resident-experts', '--ram-keep-gib', '6', '--adapt-async', '1']
    else:
        cleaned += ['--mmap-experts']
    cfg[key] = cleaned
p.write_text(json.dumps(cfg, indent=1), encoding='utf-8')
"@

if ($DryRun) {
    Write-Host "DryRun complete. Profile updated without launching Strata." -ForegroundColor Yellow
    exit 0
}

Write-Host "Starting Strata (Qwen4-35B-A3B UD-IQ4_XS) on http://127.0.0.1:8190 ..." -ForegroundColor Cyan
& $Py $StrataPy serve --profile $Profile --host 127.0.0.1 --port 8190 --offline
