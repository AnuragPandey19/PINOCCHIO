# Runs every test: the product (tests/) and research (research/tests/).
# Needs: .\scripts\setup_windows.ps1 -Dev
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: .venv not found. Run .\scripts\setup_windows.ps1 -Dev first." -ForegroundColor Red
    exit 1
}
Push-Location $Root
try { & $VenvPython -m pytest -p no:cacheprovider -q @args } finally { Pop-Location }
exit $LASTEXITCODE
