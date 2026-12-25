# Launches Local AI System Tray Icon completely hidden (pythonw.exe, no console window)
$ErrorActionPreference = "Stop"
$TempDir = "E:\Local-AI\data\temp\open_webui"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir

$PyW = "E:\Local-AI\runtimes\open-webui\.venv\Scripts\pythonw.exe"
$TrayPy = "E:\Local-AI\scripts\tray_manager.py"
if (-not (Test-Path $PyW)) {
    throw "pythonw.exe not found at $PyW"
}

Start-Process -FilePath $PyW -ArgumentList "`"$TrayPy`"" -WorkingDirectory "E:\Local-AI"
Write-Host "Local AI Tray Manager started." -ForegroundColor Green
