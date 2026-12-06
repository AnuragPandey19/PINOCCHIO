# PINOCCHIO v2.4 — Quick Start

## 1. Extract & Setup
Extract `PINOCCHIO_v2_4_FINAL_RELEASE.zip` to any local folder, open a terminal in the extracted root, and run:

### Windows (PowerShell)
```powershell
.\scripts\setup_windows.ps1
```

### Linux / macOS
```bash
bash scripts/setup_unix.sh
```

This creates `.venv/`, installs pinned dependencies from `requirements-runtime.txt`, installs `TokenOptimizer_Developer_Edition` and `PINOCCHIO` in editable mode, uses the prebuilt `frontend/dist/` bundle, and initializes `PINOCCHIO/data/pinocchio_app.db`.

## 2. Start the Platform (Offline-Ready)
### Windows
```powershell
.\scripts\run_backend.ps1
```
### Linux / macOS
```bash
bash scripts/run_backend.sh
```
- **Web UI:** `http://127.0.0.1:8000`
- **Health Check:** `http://127.0.0.1:8000/api/system/health`
- **Swagger API Docs:** `http://127.0.0.1:8000/docs`

## 3. Run the Offline Benchmark & 3 Live Demos
```powershell
.\scripts\run_demo.ps1
```
(Linux/macOS: `bash scripts/run_demo.sh`)

## 4. Run the Automated Test Suites
```powershell
.\scripts\run_tests.ps1
```
(Linux/macOS: `bash scripts/run_tests.sh`)
