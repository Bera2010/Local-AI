# Registers the Weekly Update Checker in Windows Task Scheduler AND creates 1-click Shortcuts
# in E:\Local-AI\Shortcuts\ and Windows Start Menu (Programs\Local AI).
$ErrorActionPreference = "Stop"

$Root = "E:\Local-AI"
$Scripts = "$Root\scripts"
$PyW = "$Root\runtimes\open-webui\.venv\Scripts\pythonw.exe"
$Shell = New-Object -ComObject WScript.Shell

function New-Shortcut([string]$Path, [string]$Target, [string]$Arguments, [string]$Description, [string]$IconLoc = "") {
    $dir = Split-Path -Parent $Path
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $sc = $Shell.CreateShortcut($Path)
    $sc.TargetPath = $Target
    $sc.Arguments = $Arguments
    $sc.WorkingDirectory = $Root
    $sc.Description = $Description
    $sc.WindowStyle = 7  # Minimized/hidden launch
    if ($IconLoc) { $sc.IconLocation = $IconLoc }
    $sc.Save()
}

$ShortcutDirs = @(
    "$Root\Shortcuts",
    (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Local AI")
)

foreach ($dir in $ShortcutDirs) {
    New-Shortcut `
        -Path (Join-Path $dir "Local AI Tray Manager.lnk") `
        -Target $PyW `
        -Arguments "`"$Scripts\tray_manager.py`"" `
        -Description "Mo bieu tuong khay he thong Local AI (Bat/Tat nhanh, Tu tat 2h, Check Update)" `
        -IconLoc "shell32.dll,23"

    New-Shortcut `
        -Path (Join-Path $dir "Local AI - Bat Full.lnk") `
        -Target "powershell.exe" `
        -Arguments "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Scripts\start_all.ps1`" -OpenBrowser -Notify" `
        -Description "Bat Full Local AI (Chat + Tao/Sua anh) va mo trinh duyet" `
        -IconLoc "shell32.dll,137"

    New-Shortcut `
        -Path (Join-Path $dir "Local AI - Chi Chat (Nhe RAM).lnk") `
        -Target "powershell.exe" `
        -Arguments "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Scripts\start_all.ps1`" -ChatOnly -OpenBrowser -Notify" `
        -Description "Bat Local AI che do Chi Chat (khong bat ComfyUI, nhe RAM)" `
        -IconLoc "shell32.dll,14"

    New-Shortcut `
        -Path (Join-Path $dir "Local AI - Tat sach.lnk") `
        -Target "powershell.exe" `
        -Arguments "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Scripts\stop_all.ps1`" -Notify" `
        -Description "Tat sach Local AI, giai phong 100% RAM va VRAM" `
        -IconLoc "shell32.dll,27"

    New-Shortcut `
        -Path (Join-Path $dir "Local AI - Kiem tra cap nhat.lnk") `
        -Target "powershell.exe" `
        -Arguments "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Scripts\check_updates.ps1`" -NotifyAlways -OpenReport" `
        -Description "Kiem tra ban moi Open WebUI, Strata, ComfyUI va cac model Qwen" `
        -IconLoc "shell32.dll,238"

    New-Shortcut `
        -Path (Join-Path $dir "Local AI - Krita Canvas.lnk") `
        -Target "powershell.exe" `
        -Arguments "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Scripts\start_krita.ps1`"" `
        -Description "Mo Krita 6 Portable + AI Diffusion (Qwen-Image 2.1 Turbo Canvas / Inpaint)" `
        -IconLoc "$Root\runtimes\krita\bin\krita.exe,0"
}

Write-Host "[OK] Created shortcuts in E:\Local-AI\Shortcuts\ and Start Menu -> Local AI" -ForegroundColor Green

# Register Weekly Task Scheduler job (Every Sunday 10:00 AM, StartWhenAvailable, current user, 0 background RAM)
$TaskName = "LocalAI-WeeklyUpdateCheck"
$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Scripts\check_updates.ps1`"" `
    -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 10:00AM
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Checks weekly for new versions of Open WebUI, Strata, ComfyUI, and Qwen models (read-only notification)." `
    -Force | Out-Null

$t = Get-ScheduledTask -TaskName $TaskName
Write-Host "[OK] Registered Scheduled Task '$($t.TaskName)' (State=$($t.State), Weekly Sunday 10:00 AM, StartWhenAvailable=True)" -ForegroundColor Green
