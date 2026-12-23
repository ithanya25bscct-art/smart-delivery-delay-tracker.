<#
.SYNOPSIS
    Reports whether the keylogger (klog.exe) is running and actively writing logs.

.DESCRIPTION
    Read-only by default. Prints one line per fact so an agent can parse the result:
      BUILT / NOT BUILT
      RUNNING / NOT RUNNING
      LOGGING / IDLE / NO LOGS
    Use -Start to launch it in the background if it is not running.

.EXAMPLE
    .\check.ps1
    .\check.ps1 -Start
#>

param(
    [switch]$Start
)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$exe = Join-Path $root 'klog.exe'
$logDir = Join-Path $root 'logs'

function Test-Keylogger {
    param([string]$Path)

    if (-not (Test-Path $exe)) {
        "BUILT      no"
        "RUNNING    no  (klog.exe is missing - run build.ps1 first)"
        return
    }
    "BUILT      yes  ($([math]::Round((Get-Item $exe).Length / 1KB, 1)) KB, $((Get-Item $exe).LastWriteTime))"

    $procs = @(Get-Process -Name klog -ErrorAction SilentlyContinue)
    if ($procs.Count -eq 0) {
        "RUNNING    no  (no klog.exe process found)"
        return
    }
    foreach ($p in $procs) {
        $cpu = if ($null -ne $p.CPU) { [math]::Round($p.CPU, 1) } else { 0 }
        "RUNNING    yes  pid=$($p.Id)  cpu=${cpu}s  started=$($p.StartTime)"
    }
}

Test-Keylogger -Path $exe

$latest = Get-ChildItem $logDir -Filter *.log -File -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if (-not $latest) {
    "LOGGING    no  (no .log files in logs/)"
    exit 0
}

$ageSec = [int]((Get-Date) - $latest.LastWriteTime).TotalSeconds
$sizeKb = [math]::Round($latest.Length / 1KB, 1)
"LATEST     $($latest.Name)  ${sizeKb}KB  written ${ageSec}s ago"

if ($ageSec -le 60) {
    "LOGGING    yes  (active, last keystroke ${ageSec}s ago)"
} else {
    "LOGGING    no  (idle, last keystroke ${ageSec}s ago - is the console window focused?)"
}

if (-not $Start) { exit 0 }

$running = @(Get-Process -Name klog -ErrorAction SilentlyContinue).Count -gt 0
if ($running) {
    "ACTION     already running, not starting another instance"
    exit 0
}

Write-Host "Starting klog.exe ..." -ForegroundColor Cyan
Start-Process -FilePath $exe -WorkingDirectory $root
Start-Sleep -Seconds 2
$after = @(Get-Process -Name klog -ErrorAction SilentlyContinue)
if ($after.Count -gt 0) {
    "ACTION     started pid=$($after[0].Id)"
} else {
    "ACTION     start failed - run .\klog.exe manually to see the error"
    exit 1
}
