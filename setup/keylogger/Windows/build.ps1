<#
.SYNOPSIS
    Compiles klog_main.cpp into klog.exe using the MSVC toolchain.

.DESCRIPTION
    Looks for cl.exe on PATH first, then falls back to the installed Visual Studio
    Build Tools (via vswhere). Reports clearly if no C++ toolchain is available.
    The keylogger must run with its working directory set to this folder, because it
    writes to the relative path logs/YYYY-MM-DD__HH-MM-SS.log.

.EXAMPLE
    .\build.ps1
#>

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Test-Path 'klog_main.cpp')) {
    Write-Error "klog_main.cpp not found in $root"
}

function Find-Cl {
    $cmd = Get-Command cl.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }

    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path $vswhere) {
        $install = & $vswhere -latest -products * `
            -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
            -property installationPath 2>$null
        if ($install) {
            $devcmd = Join-Path $install 'Common7\Tools\VsDevCmd.bat'
            if (Test-Path $devcmd) { return $devcmd }
        }
    }
    return $null
}

$toolchain = Find-Cl
if (-not $toolchain) {
    Write-Host ""
    Write-Host "No MSVC toolchain found." -ForegroundColor Yellow
    Write-Host "Install 'Visual Studio Build Tools' with the 'Desktop development with C++' workload:"
    Write-Host "  https://visualstudio.microsoft.com/downloads/"
    Write-Host ""
    Write-Host "klog_main.cpp is source only - without cl.exe there is no klog.exe to run."
    exit 1
}

if ($toolchain.EndsWith('.bat')) {
    Write-Host "Building with Visual Studio environment: $toolchain"
    cmd /c "`"$toolchain`" -arch=x64 >nul && cl /nologo /EHsc /O2 /std:c++17 klog_main.cpp /Fe:klog.exe"
} else {
    Write-Host "Building with cl.exe on PATH"
    & cl.exe /nologo /EHsc /O2 /std:c++17 klog_main.cpp /Fe:klog.exe
}

if ($LASTEXITCODE -ne 0 -or -not (Test-Path 'klog.exe')) {
    Write-Error "Build failed. Review the compiler output above."
}

$size = [math]::Round((Get-Item 'klog.exe').Length / 1KB, 1)
Write-Host "Built klog.exe ($size KB). Start it with .\run.ps1 or check it with .\check.ps1" -ForegroundColor Green
