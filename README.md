> **v3:** this is the v2.4 readme, kept for its setup steps. For what changed, how to connect your model and how to run the experiment, read [README_V3.md](README_V3.md). The v2.4 benchmark numbers are archived in `archive/v2_4_release/`.

# PINOCCHIO v2.4 — Portable Software Release

**PINOCCHIO** (*Budget-aware verification of AI-generated code patches*) is a full-stack academic software system for repository-aware code evidence optimization, token-budget management, and patch correctness assessment.

## What Problem It Solves
Evaluating AI-generated code patches against a full repository often exceeds LLM context windows or wastes budget on low-value boilerplate while dropping critical control-flow guards. PINOCCHIO combines:
- **Exact 0/1 Knapsack Evidence Selection** (`TokenOptimizer_Developer_Edition`) with integer-quantized utilities, deterministic tie-breaking, and protected-evidence recovery.
- **Syntax-Aware Compression** (Python `ast` + independent Tree-Sitter grammars for JS, TS, TSX, Java, C, C++) that removes redundant whitespace and non-essential comments while validating AST syntax and falling back to original source on uncertainty or missing grammars.
- **Deterministic Offline Evidence Jury** (`EvidenceJuryEngine`) and FastAPI + React/Vite web platform backed by SQLite (WAL mode).

## What It Does Not Do
- It is an **evidence optimizer**, not a code minifier or behavioral equivalence prover.
- Post-compression validation verifies **syntactic validity**, not runtime semantic equivalence.
- The Stage 4 → Stage 5 → Stage 6 downstream pipeline supports **single-bundle** evidence execution; multi-bundle split recovery is explicitly rejected with `BudgetConflictException` rather than silently dropping protected evidence.
- Live LLM calls (`-m live` / `-m live_llm`) and external GitHub/LLM APIs require internet access and API keys; the core platform and `EvidenceJuryEngine` run 100% offline.

## Technology Stack
- **Backend API:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLite (WAL mode)
- **Optimization & Compression Engine:** `TokenOptimizer_Developer_Edition` (`tiktoken`, Python `ast`, `tree-sitter` 0.27.0 + language grammars)
- **Retrieval:** `rank-bm25`, `faiss-cpu`, `sentence-transformers` (optional dense/reranking paths)
- **Frontend:** React 19, TypeScript, Vite 8, Tailwind CSS v4, Monaco Editor, Recharts (prebuilt in `frontend/dist/`)

## Quick Start (Windows)
```powershell
.\scripts\setup_windows.ps1
.\scripts\run_backend.ps1
```
Open `http://127.0.0.1:8000` (UI), `http://127.0.0.1:8000/api/system/health` (health), or `http://127.0.0.1:8000/docs` (Swagger).

## Quick Start (Linux / macOS)
```bash
bash scripts/setup_unix.sh
bash scripts/run_backend.sh
```

## Offline vs. Online Operation
- **Offline (No API keys required):** Full-stack FastAPI + React UI, SQLite persistence, TokenOptimizer Knapsack & Syntax-Aware Compression, deterministic `EvidenceJuryEngine`, and `scripts/run_demo.ps1`. Note: `tiktoken` (`cl100k_base`) caches its BPE vocabulary on first online load; on a completely air-gapped fresh installation without a pre-populated `tiktoken` cache, `TokenOptimizer` falls back to its deterministic character/word heuristic (`count_tokens()`).
- **Online (Optional API keys):** Opt-in live LLM evaluation (`OPENROUTER_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `NVIDIA_API_KEY`) and higher-rate GitHub API ingestion (`GITHUB_TOKEN`).

## Licensing
- `PINOCCHIO/` and `frontend/`: MIT License.
- `TokenOptimizer_Developer_Edition/`: `Research Prototype / Distribution Licensing Unresolved` (pending institutional/author confirmation; see [LICENSE](LICENSE) and `TokenOptimizer_Developer_Edition/LICENSE_NOTICE.md`).

## Running Tests
```powershell
.\scripts\run_tests.ps1
```
Or on Linux/macOS: `bash scripts/run_tests.sh`.

## Documentation Index
- [Quick Start](docs/guides/QUICK_START.md) | [Installation Guide](docs/guides/INSTALLATION_GUIDE.md) | [System Requirements](docs/guides/SYSTEM_REQUIREMENTS.md)
- [User Guide](docs/guides/USER_GUIDE.md) | [Developer Guide](docs/guides/DEVELOPER_GUIDE.md) | [Configuration Guide](docs/guides/CONFIGURATION_GUIDE.md)
- [Architecture](docs/guides/ARCHITECTURE.md) | [Project Structure](docs/guides/PROJECT_STRUCTURE.md) | [API Reference](docs/guides/API_REFERENCE.md)
- [Database Documentation](docs/guides/DATABASE_DOCUMENTATION.md) | [Testing & Validation](docs/guides/TESTING_AND_VALIDATION.md) | [Benchmark Methodology](docs/guides/BENCHMARK_METHODOLOGY.md)
- [Known Limitations](docs/guides/KNOWN_LIMITATIONS.md) | [Troubleshooting](docs/guides/TROUBLESHOOTING.md) | [Security](docs/guides/SECURITY.md) | [Changelog](docs/guides/CHANGELOG.md)
- Deep-dive docs: `docs/architecture/` and `docs/modules/`
