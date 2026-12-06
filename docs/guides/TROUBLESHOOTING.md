# Troubleshooting

## 1. Python Version Error
- **Symptom:** `Python 3.11 or newer is required`.
- **Fix:** Install Python 3.11+ and ensure `python` (Windows) or `python3` (Unix) resolves to it.

## 2. Windows PowerShell Execution Policy
- **Symptom:** `running scripts is disabled on this system`.
- **Fix:** Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in PowerShell, then re-run `.\scripts\setup_windows.ps1`.

## 3. Port 8000 Already in Use
- **Symptom:** `[Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000)`.
- **Fix:** Pass a custom port: `.\scripts\run_backend.ps1 -Port 8080` or `PORT=8080 bash scripts/run_backend.sh`.

## 4. Missing Tree-Sitter Grammar
- **Symptom:** Compression falls back with `missing_grammar_dependency` for a specific language.
- **Fix:** Reinstall `pip install -r requirements-runtime.txt`. Note: thanks to Phase 3.3.1 independent initialization, one missing grammar only disables that language and preserves original source safely.

## 5. Database Initialization / Locked SQLite DB
- **Symptom:** `database is locked` or missing tables.
- **Fix:** Ensure only one backend process accesses `PINOCCHIO/data/pinocchio_app.db`. To reset a corrupted dev DB, stop the server and delete `PINOCCHIO/data/pinocchio_app.db*`, then restart.

## 6. Frontend Not Loading at `/`
- **Symptom:** API routes work, but `/` returns 404.
- **Fix:** Ensure `frontend/dist/index.html` exists. If deleted, rebuild with `.\scripts\setup_windows.ps1 -RebuildFrontend` (requires Node.js 20+).
