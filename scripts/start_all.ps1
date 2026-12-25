# On-demand headless launcher for Local AI services (100% on drive E:).
# Usage:
#   start_all.ps1                       -> Starts Full stack (ComfyUI + Strata + Open WebUI + Caddy) hidden
#   start_all.ps1 -ChatOnly             -> Lightweight mode (Strata + Open WebUI + Caddy, skips ComfyUI)
#   start_all.ps1 -OpenBrowser -Notify  -> Waits for Open WebUI /health, opens PC browser + shows notification
#   start_all.ps1 -ShowConsole          -> Opens visible console windows for debugging
param(
    [switch]$ChatOnly,
    [switch]$OpenBrowser,
    [switch]$Notify,
    [switch]$ShowConsole
)
$ErrorActionPreference = "Stop"

$ScriptDir = "E:\Local-AI\scripts"
$LogDir = "E:\Local-AI\data\logs"
$RunDir = "E:\Local-AI\data\run"
New-Item -ItemType Directory -Force -Path $LogDir, $RunDir | Out-Null

$PidFile = Join-Path $RunDir "pids.json"
$pids = @{}
if (Test-Path $PidFile) {
    try {
        $existing = Get-Content $PidFile -Raw | ConvertFrom-Json
        foreach ($prop in $existing.PSObject.Properties) {
            $pids[$prop.Name] = $prop.Value
        }
    } catch {}
}

$services = @()
if (-not $ChatOnly) {
    $services += @{ Key = "comfyui";    Name = "ComfyUI";    Port = 8188; Script = "$ScriptDir\start_comfyui_safe.ps1"; WaitReady = $true }
}
$services += @(
    @{ Key = "strata";     Name = "Strata";     Port = 8190; Script = "$ScriptDir\start_strata.ps1";       WaitReady = $true },
    @{ Key = "open_webui"; Name = "Open WebUI"; Port = 3000; Script = "$ScriptDir\start_open_webui.ps1";   WaitReady = $false },
    @{ Key = "caddy";      Name = "Caddy LAN";  Port = 8443; Script = "$ScriptDir\start_https_proxy.ps1";  WaitReady = $false }
)

foreach ($svc in $services) {
    $listening = Get-NetTCPConnection -LocalPort $svc.Port -State Listen -ErrorAction SilentlyContinue
    if ($listening) {
        Write-Host "[SKIP] $($svc.Name) already running on port $($svc.Port)." -ForegroundColor Yellow
        $pids[$svc.Key] = [int]($listening | Select-Object -First 1 -ExpandProperty OwningProcess)
        continue
    }

    Write-Host "[START] $($svc.Name) (port $($svc.Port))..." -ForegroundColor Cyan
    if ($ShowConsole) {
        $proc = Start-Process powershell -PassThru -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", $svc.Script
    } else {
        $outLog = Join-Path $LogDir "$($svc.Key).log"
        $errLog = Join-Path $LogDir "$($svc.Key).err.log"
        # Rotate previous log so disk never grows unbounded
        if (Test-Path $outLog) { Move-Item -Force $outLog "$outLog.prev" -ErrorAction SilentlyContinue }
        if (Test-Path $errLog) { Move-Item -Force $errLog "$errLog.prev" -ErrorAction SilentlyContinue }
        $proc = Start-Process powershell -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $outLog `
            -RedirectStandardError $errLog `
            -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $svc.Script
    }
    $pids[$svc.Key] = $proc.Id

    if ($svc.WaitReady) {
        for ($i = 0; $i -lt 40; $i++) {
            Start-Sleep -Milliseconds 500
            if (Get-NetTCPConnection -LocalPort $svc.Port -State Listen -ErrorAction SilentlyContinue) {
                Write-Host "[READY] $($svc.Name) listening on port $($svc.Port)." -ForegroundColor Green
                break
            }
        }
    }
}

$pids | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

# Wait for Open WebUI /health before opening browser or notifying
$ready = $false
Write-Host "Waiting for Open WebUI (http://127.0.0.1:3000/health)..." -ForegroundColor Cyan
for ($i = 0; $i -lt 90; $i++) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:3000/health" -TimeoutSec 2 -ErrorAction Stop
        if ($r.StatusCode -eq 200) {
            $ready = $true
            break
        }
    } catch {}
    Start-Sleep -Milliseconds 500
}

$modeLabel = if ($ChatOnly) { "Chi Chat (Nhe RAM)" } else { "Full (Chat + Anh)" }
if ($ready) {
    Write-Host "[OK] Local AI san sang ($modeLabel)!" -ForegroundColor Green
    Write-Host "  PC:    https://bera.local  (hoac http://127.0.0.1:3000)" -ForegroundColor Green
    Write-Host "  Phone: https://bera.local  (hoac https://192.168.1.192)" -ForegroundColor Green
    if ($OpenBrowser) {
        Start-Process "http://127.0.0.1:3000"
    }
    if ($Notify) {
        & "$ScriptDir\notify_toast.ps1" -Title "Local AI da san sang ($modeLabel)" -Message "PC & Dien thoai: https://bera.local"
    }
} else {
    Write-Host "[WARN] Open WebUI chua kip phan hoi /health sau 45s. Kiem tra log tai $LogDir" -ForegroundColor Yellow
    if ($Notify) {
        & "$ScriptDir\notify_toast.ps1" -Title "Local AI khoi dong cham" -Message "Kiem tra log tai E:\Local-AI\data\logs"
    }
}
