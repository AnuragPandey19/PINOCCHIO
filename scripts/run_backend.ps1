# PINOCCHIO v2.4 — Windows Backend Runner (PowerShell 5.1+ compatible)
param(
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$ReleaseRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $ReleaseRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: Virtual environment not found. Run .\scripts\setup_windows.ps1 first." -ForegroundColor Red
    exit 1
}

$env:PYTHONPATH = "$ReleaseRoot\PINOCCHIO\src;$ReleaseRoot\TokenOptimizer_Developer_Edition\src"
Write-Host "Starting PINOCCHIO v2.4 backend + UI at http://${BindHost}:${Port} ..." -ForegroundColor Cyan
Write-Host "Health check: http://${BindHost}:${Port}/api/system/health"
Write-Host "Swagger docs: http://${BindHost}:${Port}/docs"

$global:LASTEXITCODE = 0
& $VenvPython -m uvicorn pinocchio.api.app:app --host $BindHost --port $Port
$code = $LASTEXITCODE
if ($null -ne $code -and $code -ne 0) {
    Write-Host "ERROR: 'uvicorn pinocchio.api.app:app' failed with exit code $code." -ForegroundColor Red
    exit $code
}
