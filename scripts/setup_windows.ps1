# PINOCCHIO v2.4 — Windows Setup Script (PowerShell 5.1+ compatible)
param(
    [switch]$RebuildFrontend,
    [string]$PythonExe = ""
)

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
$VenvDir = Join-Path $ReleaseRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "=== PINOCCHIO v2.4 Windows Setup ===" -ForegroundColor Cyan
Write-Host "Release root: $ReleaseRoot"

# 1. Detect Python (prefer explicit -PythonExe, then py -3.11, then python)
$PyLauncherArgs = @()
if ($PythonExe -ne "") {
    $PyBase = $PythonExe
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $global:LASTEXITCODE = 0
    $Py311Check = & py -3.11 -c "import sys; print(sys.executable)" 2>$null
    $py311Exit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($py311Exit -eq 0 -and $Py311Check) {
        $PyBase = "py"
        $PyLauncherArgs = @("-3.11")
    } else {
        $PyBase = "python"
    }
} else {
    $PyBase = "python"
}

if (-not (Get-Command $PyBase -ErrorAction SilentlyContinue)) {
    Write-Host "ERROR: Python 3.11+ was not found in PATH." -ForegroundColor Red
    exit 1
}

$PyVer = ""
Invoke-CheckedCommand -Label "$PyBase version check" -Command {
    $script:PyVer = & $PyBase @PyLauncherArgs -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"
}
Write-Host "Detected Python: $PyVer"

$PyOk = "0"
Invoke-CheckedCommand -Label "$PyBase >= 3.11 check" -Command {
    $script:PyOk = & $PyBase @PyLauncherArgs -c "import sys; print(int(sys.version_info >= (3, 11)))"
}
if ($PyOk.Trim() -ne "1") {
    Write-Host "ERROR: Python 3.11 or newer is required (detected $PyVer)." -ForegroundColor Red
    exit 1
}

# 2. Detect Node.js (optional unless rebuilding frontend)
$NodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($NodeCmd) {
    $NodeVer = ""
    Invoke-CheckedCommand -Label "node --version" -Command { $script:NodeVer = & node --version }
    Write-Host "Detected Node.js: $NodeVer"
} else {
    Write-Host "Node.js not detected. Prebuilt frontend/dist will be used." -ForegroundColor Yellow
}

# 3. Create virtual environment if missing (never overwrites existing .venv)
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment at $VenvDir ..."
    Invoke-CheckedCommand -Label "python -m venv" -Command { & $PyBase @PyLauncherArgs -m venv $VenvDir }
} else {
    Write-Host "Using existing virtual environment at $VenvDir"
}

# 4. Install Python dependencies and local editable packages
Write-Host "Installing verified Python runtime dependencies..."
Invoke-CheckedCommand -Label "pip install --upgrade pip" -Command {
    & $VenvPython -m pip install --upgrade pip
}
Invoke-CheckedCommand -Label "pip install -r requirements-runtime.txt" -Command {
    & $VenvPython -m pip install -r (Join-Path $ReleaseRoot "requirements-runtime.txt")
}
Invoke-CheckedCommand -Label "pip install -e TokenOptimizer_Developer_Edition" -Command {
    & $VenvPython -m pip install --no-deps -e (Join-Path $ReleaseRoot "TokenOptimizer_Developer_Edition")
}
Invoke-CheckedCommand -Label "pip install -e PINOCCHIO" -Command {
    & $VenvPython -m pip install --no-deps -e (Join-Path $ReleaseRoot "PINOCCHIO")
}

# 5. Optional frontend rebuild
$FrontendDir = Join-Path $ReleaseRoot "frontend"
$DistDir = Join-Path $FrontendDir "dist"
if ($RebuildFrontend -or -not (Test-Path (Join-Path $DistDir "index.html"))) {
    if (-not $NodeCmd) {
        Write-Host "ERROR: Frontend rebuild requested or dist missing, but Node.js is not installed." -ForegroundColor Red
        exit 1
    }
    Write-Host "Installing frontend dependencies and building production bundle..."
    Push-Location $FrontendDir
    try {
        Invoke-CheckedCommand -Label "npm ci" -Command { npm ci }
        Invoke-CheckedCommand -Label "npm run build" -Command { npm run build }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "Using prebuilt frontend bundle at $DistDir"
}

# 6. Ensure runtime data directory & initialize SQLite database safely
$DataDir = Join-Path $ReleaseRoot "PINOCCHIO\data"
if (-not (Test-Path $DataDir)) {
    New-Item -ItemType Directory -Path $DataDir | Out-Null
}
$DbPath = Join-Path $DataDir "pinocchio_app.db"
if (Test-Path $DbPath) {
    Write-Host "Existing SQLite database found at $DbPath (preserving existing user data)." -ForegroundColor Yellow
}
Write-Host "Initializing SQLite schema..."
$PinocchioSrc = Join-Path $ReleaseRoot "PINOCCHIO\src"
Invoke-CheckedCommand -Label "SQLite StorageEngine.initialize()" -Command {
    & $VenvPython -c "import sys; sys.path.insert(0, r'$PinocchioSrc'); from pinocchio.storage.database import StorageEngine; StorageEngine.get_instance().initialize(); print('SQLite initialized at:', StorageEngine.get_instance().db_path)"
}

Write-Host ""
Write-Host "Setup complete! Start the offline-ready server with:" -ForegroundColor Green
Write-Host "  .\scripts\run_backend.ps1"
