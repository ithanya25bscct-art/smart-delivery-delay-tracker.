<#
.SYNOPSIS
    Starts the keylogger in its own console window, with the correct working directory.
.DESCRIPTION
    klog_main.cpp writes to the relative path logs/, so the process must start here.
    Use -Hidden to suppress the console window (the hook still runs).
.EXAMPLE
    .\run.ps1
    .\run.ps1 -Hidden
#>

param(
    [switch]$Hidden
)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $root 'klog.exe'

if (-not (Test-Path $exe)) {
    Write-Error "klog.exe not found. Run .\build.ps1 first."
}

$existing = @(Get-Process -Name klog -ErrorAction SilentlyContinue)
if ($existing.Count -gt 0) {
    Write-Host "klog.exe is already running (pid=$($existing[0].Id)). Use .\check.ps1 to inspect it." -ForegroundColor Yellow
    exit 0
}

$params = @{
    FilePath         = $exe
    WorkingDirectory = $root
}
if ($Hidden) { $params.WindowStyle = 'Hidden' }

Start-Process @params
Start-Sleep -Seconds 2

$procs = @(Get-Process -Name klog -ErrorAction SilentlyContinue)
if ($procs.Count -gt 0) {
    Write-Host "Started klog.exe (pid=$($procs[0].Id)). Logs are written to $root\logs" -ForegroundColor Green
    Write-Host "Run .\check.ps1 to verify keystrokes are being captured."
} else {
    Write-Error "klog.exe did not stay running. Launch it directly to see the error message."
}
