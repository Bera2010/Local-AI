# Configures a 24-32 GiB Windows Pagefile on SSD NVMe E:\pagefile.sys
# to raise Windows Commit Limit (~38 GiB -> ~64-72 GiB) and prevent
# `[pinned-memory-exhausted]` when running ComfyUI + Strata 128K + browser together.
# Requires Administrator privileges; takes full effect after a Windows reboot.
param(
    [int]$EInitialMB = 24576,
    [int]$EMaxMB = 32768,
    [int]$CInitialMB = 4096,
    [int]$CMaxMB = 8192
)
$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host "Chay lai script voi quyen Administrator (UAC)..." -ForegroundColor Yellow
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -EInitialMB $EInitialMB -EMaxMB $EMaxMB -CInitialMB $CInitialMB -CMaxMB $CMaxMB"
    Start-Process powershell.exe -Verb RunAs -ArgumentList $argList -Wait
    exit 0
}

Write-Host "Configuring Pagefile: C:\pagefile.sys ($CInitialMB-$CMaxMB MB) + E:\pagefile.sys ($EInitialMB-$EMaxMB MB)..." -ForegroundColor Cyan

$cs = Get-WmiObject Win32_ComputerSystem -EnableAllPrivileges
if ($cs.AutomaticManagedPagefile) {
    $cs.AutomaticManagedPagefile = $false
    $null = $cs.Put()
}

function Set-OrCreatePagefile([string]$Name, [int]$InitMB, [int]$MaxMB) {
    $existing = Get-WmiObject -Query "SELECT * FROM Win32_PageFileSetting WHERE Name = '$($Name.Replace('\','\\'))'"
    if ($existing) {
        $existing.InitialSize = $InitMB
        $existing.MaximumSize = $MaxMB
        $null = $existing.Put()
    } else {
        $pf = ([WMIClass]"root\cimv2:Win32_PageFileSetting").CreateInstance()
        $pf.Name = $Name
        $pf.InitialSize = $InitMB
        $pf.MaximumSize = $MaxMB
        $null = $pf.Put()
    }
}

Set-OrCreatePagefile -Name "C:\pagefile.sys" -InitMB $CInitialMB -MaxMB $CMaxMB
Set-OrCreatePagefile -Name "E:\pagefile.sys" -InitMB $EInitialMB -MaxMB $EMaxMB

Write-Host "Current configured Pagefiles:" -ForegroundColor Green
Get-CimInstance Win32_PageFileSetting | Select-Object Name, InitialSize, MaximumSize | Format-Table -AutoSize
Write-Host "Hoan tat! Khoi dong lai Windows de Pagefile tren o E: co hieu luc day du." -ForegroundColor Yellow
Read-Host "Nhan Enter de dong"
