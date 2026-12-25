# Cleanly stops all Local AI services (Open WebUI, Caddy, Strata, ComfyUI) -> 0 RAM / 0 VRAM
param(
    [switch]$Notify
)
$ErrorActionPreference = "Continue"

$ScriptDir = "E:\Local-AI\scripts"
$PidFile = "E:\Local-AI\data\run\pids.json"

# 1. Gracefully unload Strata & ComfyUI so VRAM/RAM releases cleanly first
try { Invoke-RestMethod -Uri "http://127.0.0.1:8190/v1/unload" -Method Post -ContentType "application/json" -Body "{}" -TimeoutSec 5 | Out-Null } catch {}
try { Invoke-RestMethod -Uri "http://127.0.0.1:8188/free" -Method Post -ContentType "application/json" -Body '{"unload_models":true,"free_memory":true}' -TimeoutSec 5 | Out-Null } catch {}
Start-Sleep -Seconds 2

function Stop-PidTree([int]$TargetPid) {
    if ($TargetPid -le 4) { return $true }
    try {
        # Kill child processes first so wrapper powershell + child python/caddy all exit cleanly
        $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$TargetPid" -ErrorAction SilentlyContinue
        foreach ($ch in $children) {
            Stop-PidTree -TargetPid ([int]$ch.ProcessId) | Out-Null
        }
        Stop-Process -Id $TargetPid -Force -ErrorAction Stop
        return $true
    } catch {
        return (-not (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue))
    }
}

$stuckPids = @()

# 2. Stop processes listening on the 4 Local AI ports
foreach ($port in @(3000, 443, 8443, 8190, 8188)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $procId = [int]$c.OwningProcess
        if ($procId -gt 4) {
            Write-Host "Stopping PID $procId on port $port ..." -ForegroundColor Yellow
            if (-not (Stop-PidTree -TargetPid $procId)) {
                $stuckPids += "${procId} (port $port)"
            }
        }
    }
}

# 3. Stop wrapper powershell PIDs recorded in pids.json
if (Test-Path $PidFile) {
    try {
        $rec = Get-Content $PidFile -Raw | ConvertFrom-Json
        foreach ($prop in $rec.PSObject.Properties) {
            $procId = [int]$prop.Value
            if ($procId -gt 4 -and (Get-Process -Id $procId -ErrorAction SilentlyContinue)) {
                Stop-PidTree -TargetPid $procId | Out-Null
            }
        }
    } catch {}
    Remove-Item -Force $PidFile -ErrorAction SilentlyContinue
}

# 4. Sweep any leftover Strata / ComfyUI / Open WebUI / Caddy workers started from E:\Local-AI
Get-Process -Name "strata", "strata-vision", "caddy" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -like "*E:\Local-AI\runtimes\comfyui*main.py*" -or
    $_.CommandLine -like "*E:\Local-AI\runtimes\strata\control\strata.py*" -or
    $_.CommandLine -like "*open-webui*serve*"
} | ForEach-Object {
    if (-not (Stop-PidTree -TargetPid ([int]$_.ProcessId))) {
        $stuckPids += "$($_.ProcessId)"
    }
}

if ($stuckPids.Count -gt 0) {
    $msg = "Con tien trinh chay quyen Admin chua tat duoc: $($stuckPids -join ', '). Hay dong cua so do thu cong."
    Write-Host "[WARN] $msg" -ForegroundColor Red
    if ($Notify) {
        & "$ScriptDir\notify_toast.ps1" -Title "Local AI - Can dong thu cong" -Message $msg
    }
} else {
    Write-Host "All services stopped cleanly (0 RAM / 0 VRAM)." -ForegroundColor Green
    if ($Notify) {
        & "$ScriptDir\notify_toast.ps1" -Title "Local AI da tat sach" -Message "Da giai phong 100% RAM va VRAM cho may tinh."
    }
}
