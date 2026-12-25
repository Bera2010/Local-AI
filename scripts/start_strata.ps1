# Starts Strata (Qwen4-35B-A3B UD-IQ4_XS) on 127.0.0.1:8190 ONLY (loopback).
# Auto-selects --ram-keep-gib based on live free physical RAM:
#   >= 20 GiB free -> --ram-keep-gib 4 (Fast ~96 tok/s)
#   <  20 GiB free -> --ram-keep-gib 8 (Balanced ~62 tok/s)
param(
    [int]$RamKeepGiB = 0,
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

if ($RamKeepGiB -le 0) {
    if ($freeGiB -ge 20.0) {
        $RamKeepGiB = 4
        $modeLabel = "FAST (~96 tok/s)"
    } else {
        $RamKeepGiB = 8
        $modeLabel = "BALANCED (~62 tok/s)"
    }
} else {
    $modeLabel = "MANUAL (--ram-keep-gib $RamKeepGiB)"
}

Write-Host "Free physical RAM: ${freeGiB} GiB -> Mode: $modeLabel (--ram-keep-gib $RamKeepGiB)" -ForegroundColor Cyan

# Patch --ram-keep-gib cleanly inside profile JSON
& $Py -c @"
import json
from pathlib import Path
p = Path(r'$Profile')
cfg = json.loads(p.read_text(encoding='utf-8'))
for key in ('args', 'args_written'):
    arr = cfg.get(key)
    if isinstance(arr, list) and '--ram-keep-gib' in arr:
        idx = arr.index('--ram-keep-gib')
        if idx + 1 < len(arr):
            arr[idx + 1] = '$RamKeepGiB'
p.write_text(json.dumps(cfg, indent=1), encoding='utf-8')
"@

if ($DryRun) {
    Write-Host "DryRun complete. Profile updated without launching Strata." -ForegroundColor Yellow
    exit 0
}

Write-Host "Starting Strata (Qwen4-35B-A3B UD-IQ4_XS) on http://127.0.0.1:8190 ..." -ForegroundColor Cyan
& $Py $StrataPy serve --profile $Profile --host 127.0.0.1 --port 8190 --offline
