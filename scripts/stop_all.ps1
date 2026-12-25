# Cleanly stops all 4 local AI services (Open WebUI, Caddy, Strata, ComfyUI)
$ErrorActionPreference = "Continue"

# First try graceful unload on Strata & ComfyUI so VRAM/RAM releases cleanly
try { Invoke-RestMethod -Uri "http://127.0.0.1:8190/v1/unload" -Method Post -ContentType "application/json" -Body "{}" -TimeoutSec 5 | Out-Null } catch {}
try { Invoke-RestMethod -Uri "http://127.0.0.1:8188/free" -Method Post -ContentType "application/json" -Body '{"unload_models":true,"free_memory":true}' -TimeoutSec 5 | Out-Null } catch {}
Start-Sleep -Seconds 2

foreach ($port in @(3000, 8443, 8190, 8188)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        if ($c.OwningProcess -gt 4) {
            Write-Host "Stopping PID $($c.OwningProcess) on port $port ..." -ForegroundColor Yellow
            Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
        }
    }
}
Get-Process -Name "strata", "strata-vision" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -like "*ComfyUI*main.py*" -or $_.CommandLine -like "*strata\control\strata.py*"
} | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Write-Host "All services stopped." -ForegroundColor Green
