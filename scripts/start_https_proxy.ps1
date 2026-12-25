# Starts Caddy HTTPS reverse proxy on :8443 -> 127.0.0.1:3000 (Open WebUI)
$ErrorActionPreference = "Stop"

$CaddyExe = "E:\Local-AI\runtimes\tools\caddy.exe"
$Caddyfile = "E:\Local-AI\scripts\Caddyfile"
$Cert = "E:\Local-AI\data\certs\studio.crt"
$Key = "E:\Local-AI\data\certs\studio.key"

if (-not (Test-Path $CaddyExe)) {
    throw "Caddy not found at $CaddyExe"
}
if (-not (Test-Path $Cert) -or -not (Test-Path $Key)) {
    throw "Missing TLS cert/key in E:\Local-AI\data\certs. Run scripts\generate_local_cert.ps1 first."
}

$CaddyData = "E:\Local-AI\data\caddy"
$TempDir = "E:\Local-AI\data\temp\caddy"
New-Item -ItemType Directory -Force -Path $CaddyData, $TempDir | Out-Null
$env:XDG_DATA_HOME = $CaddyData
$env:XDG_CONFIG_HOME = $CaddyData
$env:TEMP = $TempDir
$env:TMP = $TempDir

Write-Host "Starting Caddy HTTPS proxy at https://bera.local (and :8443) -> http://127.0.0.1:3000 (Open WebUI) ..." -ForegroundColor Cyan
& $CaddyExe run --config $Caddyfile --adapter caddyfile
