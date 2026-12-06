# PINOCCHIO v2.4 — Windows Demo Runner (PowerShell 5.1+ compatible)
$ErrorActionPreference = "Stop"
$ReleaseRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $ReleaseRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: Virtual environment not found. Run .\scripts\setup_windows.ps1 first." -ForegroundColor Red
    exit 1
}

Write-Host "Running offline benchmark and 3 live demos..." -ForegroundColor Cyan
$global:LASTEXITCODE = 0
& $VenvPython (Join-Path $ReleaseRoot "examples\run_benchmark_and_demos.py")
$code = $LASTEXITCODE
if ($null -ne $code -and $code -ne 0) {
    Write-Host "ERROR: 'examples/run_benchmark_and_demos.py' failed with exit code $code." -ForegroundColor Red
    exit $code
}

Write-Host "Offline demo completed successfully." -ForegroundColor Green
