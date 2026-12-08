# PINOCCHIO

PINOCCHIO checks a code patch (a GitHub pull request) and gives a verdict: **ACCEPT**, **REJECT** or **ABSTAIN**.

It reads the patch, picks the most relevant code from the repository, fits it into a fixed token budget, and asks a local LLM "jury" to judge the change. You get the verdict together with the evidence the jury saw.

> **Status: v4 in progress.** This is the v4 restructure (Phase 1). The code was reorganised, but it behaves exactly like v3.
> The graded v3 release is tagged [`v3.0-final`](../../tree/v3.0-final). Its numbers (AUC 0.641, Rule A 102/150, and the rest) belong to v3 only; v4 numbers will be measured and reported separately.

## Quick start (Windows)

You need **Python 3.11 or 3.12** and **[LM Studio](https://lmstudio.ai/)** with a model loaded (we use Qwen3-14B).

1. **Set up once** (PowerShell, in this folder):
   ```powershell
   .\scripts\setup_windows.ps1
   ```
2. **Add your settings.** Copy `.env.example` to `.env` and fill in what you need, for example a GitHub token. `.env` is never committed.
3. **Start LM Studio** and load the model. It must answer at `http://127.0.0.1:1234/v1`.
4. **Double-click `start_pinocchio.bat`.** It starts the backend and opens the website.

On Linux or macOS: `./scripts/setup_unix.sh`, then `.venv/bin/python -m uvicorn pinocchio.web.app:app --port 8000`.

## Running the tests

```powershell
.\scripts\setup_windows.ps1 -Dev    # once: adds the test and research tools
.\scripts\run_tests.ps1
```

## How the code is organised

| Folder | What is in it |
|---|---|
| `src/pinocchio/web/` | The website and HTTP API (FastAPI), sign-in, the single-page site |
| `src/pinocchio/core/` | The verification pipeline, database, decision rules, shared errors |
| `src/pinocchio/ingest/` | Reading a PR from GitHub, parsing diffs and code (tree-sitter), widening changes to whole functions |
| `src/pinocchio/retrieve/` | Finding related code: keyword search (BM25), embeddings + FAISS, rank fusion, reranking |
| `src/pinocchio/budget/` | Token counting, chunk scoring, the knapsack that fits evidence into the budget, compression |
| `src/pinocchio/jury/` | The LLM jury, its model clients, and how the jurors' opinions are combined |
| `tests/` | Tests for the product |
| `research/` | Experiments, benchmark, calibration, the paper's scripts and results, and their tests. The product never imports this. |
| `paper/` | The conference paper |
| `docs/` | Guides and reports (being rewritten for v4) |
| `examples/` | A small demo repository and patch |

## Licence

MIT. See `LICENSE`.
