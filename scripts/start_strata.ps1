# Starts Strata (Qwen4-35B-A3B UD-IQ4_XS) on 127.0.0.1:8190 ONLY (loopback).
# Uses Python 3.12 from E:\Local-AI\runtimes\open-webui\.venv and keeps ALL temp on E:.
# Modes:
#   ssd  (default): --ram-keep-gib 12 --conversation-cache-mib 0 --adapt-async 1 (cold experts on E: NVMe)
#   fast          : --ram-keep-gib 6  --conversation-cache-mib 0 --adapt-async 1 (>= 22 GiB free RAM)
#   auto          : picks 'fast' if >= 22 GiB RAM free, else 'ssd'
param(
    [ValidateSet("ssd", "auto", "fast")]
    [string]$Mode = "ssd",
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"

$TempDir = "E:\Local-AI\data\temp\strata"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir

$Py = "E:\Local-AI\runtimes\open-webui\.venv\Scripts\python.exe"
$StrataPy = "E:\Local-AI\runtimes\strata\control\strata.py"
$Profile = "E:\Local-AI\runtimes\strata\control\strata-qwen4-35b-a3b-ud-iq4_xs.json"

if (-not (Test-Path $Profile)) {
    throw "Strata profile not found at $Profile"
}

$os = Get-CimInstance Win32_OperatingSystem
$freeGiB = [math]::Round(($os.FreePhysicalMemory * 1KB) / 1GB, 2)

if ($Mode -eq "auto") {
    $Mode = if ($freeGiB -ge 22.0) { "fast" } else { "ssd" }
}
$keepGiB = if ($Mode -eq "fast") { 6 } else { 12 }

Write-Host "Free physical RAM: ${freeGiB} GiB -> Strata mode: $($Mode.ToUpper()) (keep ${keepGiB} GiB RAM free, cold experts on E: NVMe)" -ForegroundColor Cyan

& $Py -c @"
import json
from pathlib import Path
p = Path(r'$Profile')
cfg = json.loads(p.read_text(encoding='utf-8'))
keep = '$keepGiB'
cfg['idle_unload_s'] = 120
for key in ('args', 'args_written'):
    arr = cfg.get(key)
    if not isinstance(arr, list):
        continue
    cleaned = []
    i = 0
    while i < len(arr):
        if arr[i] in ('--resident-experts', '--mmap-experts'):
            i += 1
        elif arr[i] in ('--ram-keep-gib', '--adapt-async', '--conversation-cache-mib'):
            i += 2
        else:
            cleaned.append(arr[i])
            i += 1
    cleaned += ['--ram-keep-gib', keep, '--conversation-cache-mib', '0', '--adapt-async', '1']
    cfg[key] = cleaned
p.write_text(json.dumps(cfg, indent=1), encoding='utf-8')
"@

if ($DryRun) {
    Write-Host "DryRun complete. Profile updated without launching Strata." -ForegroundColor Yellow
    exit 0
}

Write-Host "Starting Strata (Qwen4-35B-A3B UD-IQ4_XS) on http://127.0.0.1:8190 ..." -ForegroundColor Cyan
& $Py $StrataPy serve --profile $Profile --host 127.0.0.1 --port 8190 --offline
