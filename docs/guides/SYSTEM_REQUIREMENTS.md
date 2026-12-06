# System Requirements

| Component | Requirement | Verified Version | Notes |
|---|---|---|---|
| **Python** | `3.11` (`>= 3.11` supported; `3.11.x` recommended for pinned wheels) | `3.11.15` | `setup_windows.ps1` prefers `py -3.11` when available |
| **Operating System** | Windows 10/11, Linux, macOS | Windows 11 (`win32`) | Unix scripts provided; verified on Windows |
| **Node.js** | Optional (`>= 20`) | Only for frontend rebuild | Prebuilt `frontend/dist/` is included |
| **RAM** | 4 GB minimum (8 GB recommended) | — | Higher if loading `torch` / `sentence-transformers` |
| **Disk Space** | ~3–5 GB for full `.venv` (incl. `torch`/`faiss`) | — | Core source + docs < 20 MB |
| **Network** | Internet for `pip install` & first-run `tiktoken` BPE cache (optional heuristic fallback offline) | — | No API keys required for offline operation |
| **Ports** | TCP `8000` (Backend + UI), `5173` (Vite dev only) | `127.0.0.1:8000` | Configurable via `--port` / `PORT` |
