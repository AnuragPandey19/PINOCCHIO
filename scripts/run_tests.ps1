# PINOCCHIO v2.4 — Windows Test Runner (PowerShell 5.1+ compatible)
$ErrorActionPreference = "Stop"

function Invoke-CheckedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][scriptblock]$Command
    )
    $global:LASTEXITCODE = 0
    & $Command
    $code = $LASTEXITCODE
    if ($null -ne $code -and $code -ne 0) {
        Write-Host "ERROR: '$Label' failed with exit code $code." -ForegroundColor Red
        exit $code
    }
}

$ReleaseRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $ReleaseRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: Virtual environment not found. Run .\scripts\setup_windows.ps1 first." -ForegroundColor Red
    exit 1
}

Write-Host "=== Running TokenOptimizer_Developer_Edition Suite ===" -ForegroundColor Cyan
Invoke-CheckedCommand -Label "pytest TokenOptimizer_Developer_Edition/tests" -Command {
    & $VenvPython -m pytest (Join-Path $ReleaseRoot "TokenOptimizer_Developer_Edition\tests") -q
}

Write-Host "=== Running PINOCCHIO Suite ===" -ForegroundColor Cyan
Invoke-CheckedCommand -Label "pytest PINOCCHIO/tests" -Command {
    & $VenvPython -m pytest (Join-Path $ReleaseRoot "PINOCCHIO\tests") -q
}

Write-Host "All test suites completed successfully." -ForegroundColor Green
