# PINOCCHIO v4 - one-time setup on Windows (PowerShell 5.1+).
#   .\scripts\setup_windows.ps1          app only
#   .\scripts\setup_windows.ps1 -Dev     app + tests + research tools
param(
    [switch]$Dev,
    [string]$PythonExe = ""
)
$ErrorActionPreference = "Stop"

function Invoke-Checked([string]$Label, [scriptblock]$Command) {
    $global:LASTEXITCODE = 0
    & $Command
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: '$Label' failed with exit code $LASTEXITCODE." -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
Write-Host "=== PINOCCHIO v4 setup ===" -ForegroundColor Cyan

# 1. Find Python 3.12 or 3.11
if ($PythonExe -ne "") { $Py = @($PythonExe) }
elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $Py = $null
    $ErrorActionPreference = "Continue"     # probing: a missing version is not an error
    foreach ($v in "-3.12", "-3.11") {
        $global:LASTEXITCODE = 0
        & py $v -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) { $Py = @("py", $v); break }
    }
    $ErrorActionPreference = "Stop"
    if (-not $Py) { $Py = @("python") }
} else { $Py = @("python") }
$PyArgs = @(); if ($Py.Count -gt 1) { $PyArgs = $Py[1..($Py.Count - 1)] }
$ok = & $Py[0] @PyArgs -c "import sys; print(int(sys.version_info >= (3, 11)))"
if ($ok -ne "1") { Write-Host "ERROR: Python 3.11 or newer is required." -ForegroundColor Red; exit 1 }

# 2. Virtual environment (an existing one is kept)
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating .venv ..."
    Invoke-Checked "python -m venv" { & $Py[0] @PyArgs -m venv (Join-Path $Root ".venv") }
}

# 3. Install PINOCCHIO (editable, so code changes apply without reinstalling)
Invoke-Checked "pip upgrade" { & $VenvPython -m pip install --upgrade pip }
$target = if ($Dev) { "$Root[dev,research]" } else { "$Root" }
Write-Host "Installing $target ..."
Invoke-Checked "pip install" { & $VenvPython -m pip install -e $target }

# 4. Create the app database if it does not exist (existing data is kept)
Invoke-Checked "database init" {
    & $VenvPython -c "from pinocchio.core.storage import StorageEngine; s = StorageEngine.get_instance(); s.initialize(); print('Database:', s.db_path)"
}

Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "  Start the app:   double-click start_pinocchio.bat"
if ($Dev) { Write-Host "  Run the tests:   .\scripts\run_tests.ps1" }
