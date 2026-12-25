# Sends a clean Windows desktop notification (zero extra dependencies, PS 5.1 compatible)
param(
    [string]$Title = "Local AI",
    [string]$Message = ""
)
$ErrorActionPreference = "SilentlyContinue"

try {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $ni = New-Object System.Windows.Forms.NotifyIcon
    $ni.Icon = [System.Drawing.SystemIcons]::Information
    $ni.BalloonTipIcon = [System.Windows.Forms.ToolTipIcon]::Info
    $ni.BalloonTipTitle = $Title
    $ni.BalloonTipText = $Message
    $ni.Visible = $true
    $ni.ShowBalloonTip(5000)
    Start-Sleep -Milliseconds 1200
    $ni.Dispose()
} catch {}
