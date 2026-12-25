# Installs E:\Local-AI\data\certs\mkcert_ca\rootCA.pem into Windows Trusted Root store
# so Chrome, Edge, and Coc Coc trust https://bera.local without any "Unsafe" warning.
$ErrorActionPreference = "Stop"

$env:CAROOT = "E:\Local-AI\data\certs\mkcert_ca"
$mkExe = "E:\Local-AI\runtimes\tools\mkcert.exe"
if (-not (Test-Path "$env:CAROOT\rootCA.pem")) {
    throw "Root CA not found at $env:CAROOT\rootCA.pem"
}

Write-Host "Installing Local AI Root CA into Windows Trusted Root store (click Yes on Windows prompt)..." -ForegroundColor Cyan
& $mkExe -install
if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] PC now trusts https://bera.local! Restart your browser to clear old warning." -ForegroundColor Green
    & "E:\Local-AI\scripts\notify_toast.ps1" -Title "Da cai chung chi tren PC" -Message "Hay mo lai trinh duyet va truy cap https://bera.local (het bao Unsafe)."
}
