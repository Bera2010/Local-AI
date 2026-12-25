# Starts all 4 services in separate PowerShell windows (100% on drive E:):
#   1. ComfyUI 0.50.0  -> http://127.0.0.1:8188 (loopback only)
#   2. Strata Qwen4    -> http://127.0.0.1:8190 (loopback only)
#   3. Open WebUI      -> http://127.0.0.1:3000 (loopback only)
#   4. Caddy HTTPS LAN -> https://192.168.1.192:8443 -> 127.0.0.1:3000
$ErrorActionPreference = "Stop"
$s = "E:\Local-AI\scripts"

Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "$s\start_comfyui_safe.ps1"
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "$s\start_strata.ps1"
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "$s\start_open_webui.ps1"
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "$s\start_https_proxy.ps1"

Write-Host "Launched ComfyUI (:8188), Strata (:8190), Open WebUI (:3000), and Caddy HTTPS (:8443)." -ForegroundColor Green
Write-Host "Open on PC:    http://127.0.0.1:3000" -ForegroundColor Cyan
Write-Host "Open on Phone: https://192.168.1.192:8443" -ForegroundColor Cyan
