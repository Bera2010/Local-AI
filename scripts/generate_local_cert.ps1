# Generates a local HTTPS certificate for LAN access (e.g. https://192.168.1.192:8443)
param(
    [string]$LanIp = "192.168.1.192",
    [string]$HostName = "bera.local",
    [string]$OutDir = "E:\Local-AI\data\certs"
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$env:CAROOT = Join-Path $OutDir "mkcert_ca"
$PubDir = Join-Path $OutDir "public"
New-Item -ItemType Directory -Force -Path $env:CAROOT, $PubDir | Out-Null

$openssl = Get-Command openssl -ErrorAction SilentlyContinue
$mkcert = Get-Command mkcert -ErrorAction SilentlyContinue
if (-not $mkcert -and (Test-Path "E:\Local-AI\runtimes\tools\mkcert.exe")) {
    $mkcert = Get-Item "E:\Local-AI\runtimes\tools\mkcert.exe"
}

if ($mkcert) {
    $mkExe = if ($mkcert.Source) { $mkcert.Source } else { $mkcert.FullName }
    Write-Host "Using mkcert ($mkExe) to generate trusted LAN certificate ($HostName, $LanIp)..." -ForegroundColor Cyan
    & $mkExe -cert-file "$OutDir\studio.crt" -key-file "$OutDir\studio.key" $HostName localhost 127.0.0.1 $LanIp
    if (Test-Path "$env:CAROOT\rootCA.pem") {
        Copy-Item -Force "$env:CAROOT\rootCA.pem" "$PubDir\rootCA.crt"
    }
    Write-Host "Saved: $OutDir\studio.crt, $OutDir\studio.key, and public $PubDir\rootCA.crt" -ForegroundColor Green
    exit 0
}

if ($openssl) {
    Write-Host "Using openssl to generate self-signed LAN certificate..." -ForegroundColor Cyan
    $cnf = Join-Path $OutDir "san.cnf"
    @"
[req]
default_bits = 2048
prompt = no
default_md = sha256
x509_extensions = v3_req
distinguished_name = dn
[dn]
CN = $LanIp
[v3_req]
subjectAltName = @alt_names
[alt_names]
DNS.1 = localhost
IP.1 = 127.0.0.1
IP.2 = $LanIp
"@ | Set-Content -Path $cnf -Encoding ASCII
    & openssl req -x509 -nodes -days 365 -newkey rsa:2048 `
        -keyout "$OutDir\studio.key" -out "$OutDir\studio.crt" -config $cnf
    Write-Host "Saved: $OutDir\studio.crt and $OutDir\studio.key" -ForegroundColor Green
    exit 0
}

Write-Host "Neither mkcert nor openssl found on PATH." -ForegroundColor Yellow
Write-Host "Creating Windows self-signed certificate (PFX) in $OutDir\studio.pfx..." -ForegroundColor Cyan
$cert = New-SelfSignedCertificate `
    -DnsName "localhost" `
    -TextExtension @("2.5.29.17={text}DNS=localhost&IPAddress=127.0.0.1&IPAddress=$LanIp") `
    -CertStoreLocation "Cert:\CurrentUser\My" `
    -NotAfter (Get-Date).AddYears(1) `
    -FriendlyName "Local AI Studio LAN"
$pwd = Read-Host -AsSecureString "Enter password to protect studio.pfx"
Export-PfxCertificate -Cert $cert -FilePath "$OutDir\studio.pfx" -Password $pwd | Out-Null
Write-Host "Saved: $OutDir\studio.pfx (Install mkcert later for phone-trusted HTTPS without warnings)." -ForegroundColor Green
