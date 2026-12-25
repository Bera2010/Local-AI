# Idempotent launcher for all 4 services (100% on drive E:):
# Skips any service whose port is already listening.
#   1. ComfyUI 0.50.0  -> http://127.0.0.1:8188 (loopback only)
#   2. Strata Qwen4    -> http://127.0.0.1:8190 (loopback only)
#   3. Open WebUI      -> http://127.0.0.1:3000 (loopback only)
#   4. Caddy HTTPS LAN -> https://192.168.1.192:8443 -> 127.0.0.1:3000
$ErrorActionPreference = "Stop"
$s = "E:\Local-AI\scripts"

$services = @(
    @{ Name = "ComfyUI";    Port = 8188; Script = "$s\start_comfyui_safe.ps1"; WaitReady = $true },
    @{ Name = "Strata";     Port = 8190; Script = "$s\start_strata.ps1";       WaitReady = $true },
    @{ Name = "Open WebUI"; Port = 3000; Script = "$s\start_open_webui.ps1";   WaitReady = $false },
    @{ Name = "Caddy LAN";  Port = 8443; Script = "$s\start_https_proxy.ps1";  WaitReady = $false }
)

foreach ($svc in $services) {
    $listening = Get-NetTCPConnection -LocalPort $svc.Port -State Listen -ErrorAction SilentlyContinue
    if ($listening) {
        Write-Host "[SKIP] $($svc.Name) already running on port $($svc.Port)." -ForegroundColor Yellow
    } else {
        Write-Host "[START] $($svc.Name) (port $($svc.Port))..." -ForegroundColor Cyan
        Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", $svc.Script
        if ($svc.WaitReady) {
            for ($i = 0; $i -lt 30; $i++) {
                Start-Sleep -Milliseconds 500
                if (Get-NetTCPConnection -LocalPort $svc.Port -State Listen -ErrorAction SilentlyContinue) {
                    Write-Host "[READY] $($svc.Name) listening on port $($svc.Port)." -ForegroundColor Green
                    break
                }
            }
        }
    }
}

Write-Host ""
Write-Host "PC:    http://127.0.0.1:3000" -ForegroundColor Green
Write-Host "Phone: https://192.168.1.192:8443" -ForegroundColor Green
