# Starts Strata (Qwen4-35B-A3B UD-IQ4_XS) on 127.0.0.1:8190 ONLY (loopback).
# Uses Python 3.12 from E:\Local-AI\runtimes\open-webui\.venv and keeps ALL temp on E:.
# Automatically runs ComfyUI POST /free via Strata's native `before_load` hook before loading Qwen4,
# freeing ComfyUI's RAM+VRAM so hot experts fit in RAM+VRAM while cold experts stream from E: NVMe.
param(
    [int]$HeadroomGiB = 7,
    [int]$IdleUnloadSec = 60,
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"

$TempDir = "E:\Local-AI\data\temp\strata"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir
$env:STRATA_RESIDENT_HEADROOM_GIB = "$HeadroomGiB"

$Py = "E:\Local-AI\runtimes\open-webui\.venv\Scripts\python.exe"
$StrataPy = "E:\Local-AI\runtimes\strata\control\strata.py"
$Profile = "E:\Local-AI\runtimes\strata\control\strata-qwen4-35b-a3b-ud-iq4_xs.json"

if (-not (Test-Path $Profile)) {
    throw "Strata profile not found at $Profile"
}

Write-Host "Configuring Strata: headroom=${HeadroomGiB}GiB, idle_unload=${IdleUnloadSec}s, ComfyUI auto-free before_load..." -ForegroundColor Cyan

@'
import json, sys
from pathlib import Path

profile_path, keep, idle_s = sys.argv[1], sys.argv[2], int(sys.argv[3])
p = Path(profile_path)
cfg = json.loads(p.read_text(encoding="utf-8"))
cfg["idle_unload_s"] = idle_s
cfg["lazy_load"] = True
cfg["before_load"] = [
    "curl.exe", "-sf", "-X", "POST", "http://127.0.0.1:8188/free",
    "-H", "Content-Type: application/json",
    "-d", json.dumps({"unload_models": True, "free_memory": True}),
]
cfg["before_load_ignore_failure"] = True
cfg["before_load_timeout_s"] = 10
cfg["env"] = {**(cfg.get("env") or {}), "STRATA_RESIDENT_HEADROOM_GIB": keep}

for key in ("args", "args_written"):
    arr = cfg.get(key)
    if not isinstance(arr, list):
        continue
    cleaned = []
    i = 0
    while i < len(arr):
        if arr[i] in ("--resident-experts", "--mmap-experts"):
            i += 1
        elif arr[i] in ("--ram-keep-gib", "--adapt-async", "--conversation-cache-mib"):
            i += 2
        else:
            cleaned.append(arr[i])
            i += 1
    cleaned += ["--resident-experts", "--ram-keep-gib", keep, "--conversation-cache-mib", "0", "--adapt-async", "1"]
    cfg[key] = cleaned

p.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
'@ | & $Py - $Profile "$HeadroomGiB" "$IdleUnloadSec"

if ($DryRun) {
    Write-Host "DryRun complete. Profile updated without launching Strata." -ForegroundColor Yellow
    exit 0
}

Write-Host "Starting Strata (Qwen4-35B-A3B UD-IQ4_XS) on http://127.0.0.1:8190 ..." -ForegroundColor Cyan
& $Py $StrataPy serve --profile $Profile --host 127.0.0.1 --port 8190
