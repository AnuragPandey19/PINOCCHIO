# Configuration Guide

## 1. Environment File (`.env`)
No `.env` file is packaged in this release. All core features work with default values.
To customize settings or add optional API keys, copy `config/.env.example` to `PINOCCHIO/.env`:
```powershell
Copy-Item config\.env.example PINOCCHIO\.env
```

## 2. Offline vs. Online Features
| Feature | Internet Required? | API Key Required? | Notes |
|---|---|---|---|
| FastAPI Backend + React UI (`uvicorn`) | No | No | Serves prebuilt `frontend/dist/` locally |
| SQLite Persistence (`pinocchio_app.db`) | No | No | Auto-created in `PINOCCHIO/data/` |
| `TokenOptimizer` Knapsack & Compression | No (heuristic) / First-run `tiktoken` cache | No | Uses cached `tiktoken` (`cl100k_base`) when present; falls back to deterministic heuristic if uncached offline |
| Deterministic `EvidenceJuryEngine` | No | No | `JuryExecutionMode.OFFLINE_TEST` / rule consensus |
| Opt-in Live LLM Evaluation (`-m live_llm`) | **Yes** | **Yes** | `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, or `NVIDIA_API_KEY` |
| Authenticated GitHub Repo Fetching | **Yes** | Optional | `GITHUB_TOKEN` raises rate limit from 60 to 5,000 req/hr |

## 3. Supported Environment Variables (`config/.env.example`)
- `PINOCCHIO_DATA_DIR` (default: `data`)
- `PINOCCHIO_CACHE_DIR` (default: `data/cache`)
- `PINOCCHIO_RUNS_DIR` (default: `experiments/runs`)
- `PINOCCHIO_TOKENIZER` (default: `cl100k_base`)
- `PINOCCHIO_SEED` (default: `20260905`)
- `PINOCCHIO_DEFAULT_BUDGET` (default: `4000`)
- `PINOCCHIO_MAX_STEPS` (default: `10`)
- `PINOCCHIO_LOG_LEVEL` (default: `INFO`)
- Optional provider keys: `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `NVIDIA_API_KEY`, `NVIDIA_MODEL`, `GITHUB_TOKEN`

## 4. Ports & Database Initialization
- **Default Port:** `8000` (`127.0.0.1:8000`). Override via `.\scripts\run_backend.ps1 -Port 8080` or `PORT=8080 bash scripts/run_backend.sh`.
- **Vite Dev Port (dev only):** `5173` (proxies `/api` to `http://localhost:8000`).
- **Database:** `StorageEngine.get_instance().initialize()` runs automatically on FastAPI `lifespan` startup and creates `PINOCCHIO/data/pinocchio_app.db` in SQLite WAL mode.
