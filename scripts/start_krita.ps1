# Launches Krita 6.0.5 Portable (on E:) pre-wired to ComfyUI (127.0.0.1:8188) + Qwen-Image 2.1 Turbo.
# Keeps ALL temp/cache/plugin data strictly on E:\Local-AI\data\krita\.
param(
    [switch]$SkipComfyCheck
)
$ErrorActionPreference = "Stop"

$Root = "E:\Local-AI"
$KritaExe = "$Root\runtimes\krita\bin\krita.exe"
$KritaTemp = "$Root\data\temp\krita"
$KritaAppData = "$Root\data\krita\appdata"
$KritaLocalData = "$Root\data\krita\localdata"

if (-not (Test-Path $KritaExe)) {
    throw "Krita Portable not found at $KritaExe"
}

New-Item -ItemType Directory -Force -Path $KritaTemp, $KritaAppData, $KritaLocalData | Out-Null
$env:TEMP = $KritaTemp
$env:TMP = $KritaTemp

# Ensure ComfyUI (:8188) is running so Krita AI Diffusion connects immediately on startup
if (-not $SkipComfyCheck) {
    $comfyUp = $false
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:8188/system_stats" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        if ($r.StatusCode -eq 200) { $comfyUp = $true }
    } catch {}

    if (-not $comfyUp) {
        Write-Host "ComfyUI :8188 chua bat -> dang tu dong khoi dong ComfyUI (an)..." -ForegroundColor Cyan
        $comfyLog = "$Root\data\logs\comfyui.log"
        New-Item -ItemType Directory -Force -Path "$Root\data\logs" | Out-Null
        Start-Process powershell.exe -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$Root\scripts\start_comfyui_safe.ps1`"" -RedirectStandardOutput $comfyLog -RedirectStandardError "$Root\data\logs\comfyui.err.log"
        for ($i = 0; $i -lt 60; $i++) {
            try {
                $r = Invoke-WebRequest -Uri "http://127.0.0.1:8188/system_stats" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
                if ($r.StatusCode -eq 200) { $comfyUp = $true; break }
            } catch {}
            Start-Sleep -Milliseconds 500
        }
    }
}

Write-Host "Launching Krita 6.0.5 Portable (Qwen-Image 2.1 Turbo -> http://127.0.0.1:8188)..." -ForegroundColor Green
Start-Process -FilePath $KritaExe -WorkingDirectory $Root
