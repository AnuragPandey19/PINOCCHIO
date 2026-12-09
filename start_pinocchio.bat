@echo off
setlocal
title PINOCCHIO launcher
rem ------------------------------------------------------------------
rem  Starts the PINOCCHIO backend in its own window and opens the website.
rem  Double-click this file, or run it from a terminal.
rem  Start LM Studio and load the model first, so the jury can answer.
rem ------------------------------------------------------------------
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
set "URL=http://127.0.0.1:8000/"

if not exist "%PY%" (
  echo ERROR: .venv not found. Run scripts\setup_windows.ps1 once first.
  pause
  exit /b 1
)

rem --- settings for the local model (these override .env) ---
set "PYTHONPATH=%~dp0src"
set "PINOCCHIO_LLM_BASE_URL=http://127.0.0.1:1234/v1"
set "PINOCCHIO_LLM_MAX_TOKENS=1024"

rem --- is the backend already running? then just open the site ---
curl -s -o nul "%URL%" >nul 2>&1
if %errorlevel%==0 (
  echo PINOCCHIO is already running. Opening %URL%
  echo It keeps the code it started with. After an update, close the window titled
  echo "PINOCCHIO backend" and run this file again to load the new code.
  start "" "%URL%"
  exit /b 0
)

rem --- warn (but continue) if LM Studio is not answering ---
curl -s -o nul -m 3 "http://127.0.0.1:1234/v1/models" >nul 2>&1
if not %errorlevel%==0 (
  echo WARNING: LM Studio is not answering on port 1234.
  echo          Start it and load the model, or verifications will fail.
  echo.
)

echo Starting the PINOCCHIO backend in a new window...
start "PINOCCHIO backend - close this window to stop" cmd /k ""%PY%" -m uvicorn pinocchio.web.app:app --host 127.0.0.1 --port 8000"

rem --- wait up to 60 seconds for the server to come up ---
set /a tries=0
:wait
timeout /t 1 /nobreak >nul
curl -s -o nul "%URL%" >nul 2>&1
if %errorlevel%==0 goto ready
set /a tries+=1
if %tries% lss 60 goto wait
echo ERROR: the backend did not start within 60 seconds. Check the backend window for the error.
pause
exit /b 1

:ready
echo Backend is up. Opening %URL%
start "" "%URL%"
exit /b 0
