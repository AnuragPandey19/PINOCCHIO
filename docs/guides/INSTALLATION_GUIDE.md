# Installation Guide

## Prerequisites
- **Python:** 3.11 or newer (`3.11.15` verified).
- **Node.js:** not needed. The website is one HTML file served by the backend (v3).
- **OS:** Windows 10/11 (PowerShell) or Linux/macOS (Bash). Note: Windows users without elevated symlink privileges will see 1 expected skipped symlink isolation test.

## Automated Setup (Recommended)
### Windows
```powershell
.\scripts\setup_windows.ps1
```

### Linux / macOS
```bash
bash scripts/setup_unix.sh
```

## Manual Setup
```bash
python -m venv .venv
# Activate .venv (Windows: .\.venv\Scripts\Activate.ps1 | Unix: source .venv/bin/activate)
pip install --upgrade pip
pip install -r requirements-runtime.txt
pip install --no-deps -e ./TokenOptimizer_Developer_Edition
pip install --no-deps -e ./PINOCCHIO
```
Initialize SQLite database:
```bash
python -c "import sys; sys.path.insert(0, 'PINOCCHIO/src'); from pinocchio.storage.database import StorageEngine; StorageEngine.get_instance().initialize()"
```

## Dependency Files Included
- `requirements-runtime.txt`: Exact pinned runtime, API, Tree-Sitter, retrieval, and pytest versions from the verified environment.
- `PINOCCHIO/pyproject.toml` & `PINOCCHIO/requirements.txt`: Core PINOCCHIO package metadata.
- `TokenOptimizer_Developer_Edition/pyproject.toml` & `requirements.txt`: Standalone optimizer metadata (stdlib core + `[treesitter]`, `[tokenizer]`, `[app]`, `[full]`, `[dev]` extras).
