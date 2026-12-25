# Wrapper to run Local AI Weekly Update Checker cleanly (100% on drive E:)
param(
    [switch]$NotifyAlways,
    [switch]$OpenReport
)
$ErrorActionPreference = "Stop"

$TempDir = "E:\Local-AI\data\temp\open_webui"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir

$Py = "E:\Local-AI\runtimes\open-webui\.venv\Scripts\python.exe"
$Script = "E:\Local-AI\scripts\check_updates.py"

$pyArgs = @($Script)
if ($NotifyAlways) { $pyArgs += "--notify-always" }
if ($OpenReport) { $pyArgs += "--open-report" }

& $Py @pyArgs
