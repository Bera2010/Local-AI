# Hardened ComfyUI 0.50.0 launcher (loopback ONLY: 127.0.0.1:8188)
# Do NOT use the default run_nvidia_gpu.bat for Studio.
$ErrorActionPreference = "Stop"

$PortableDir = "E:\Local-AI\runtimes\comfyui\ComfyUI_windows_portable"
$PythonExe = Join-Path $PortableDir "python_embeded\python.exe"
$MainPy = Join-Path $PortableDir "ComfyUI\main.py"
$ExtraPaths = "E:\Local-AI\scripts\extra_model_paths.yaml"
$TempDir = "E:\Local-AI\data\temp\comfyui"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir

if (-not (Test-Path $PythonExe)) {
    throw "Embedded Python not found at $PythonExe"
}

Write-Host "Starting ComfyUI 0.50.0 on http://127.0.0.1:8188 (loopback only, TEMP on E:)..." -ForegroundColor Cyan
& $PythonExe -s $MainPy `
    --windows-standalone-build `
    --listen 127.0.0.1 `
    --port 8188 `
    --disable-auto-launch `
    --temp-directory $TempDir `
    --extra-model-paths-config $ExtraPaths
