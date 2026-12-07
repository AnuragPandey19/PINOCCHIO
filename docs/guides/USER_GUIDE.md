# User Guide

## 1. Starting the Application
1. Run setup once: `.\scripts\setup_windows.ps1` (or `bash scripts/setup_unix.sh`).
2. Start the server: `.\scripts\run_backend.ps1` (or `bash scripts/run_backend.sh`).
3. Open `http://127.0.0.1:8000` in your browser.

## 2. Navigating the website (v3)
- **Public pages:** Home (what it does, how it works), About (the problem, the jury, results, team) and Contact (a form; messages are stored on this server).
- **Sign in / Create account:** local accounts; passwords are stored as salted PBKDF2 hashes.
- **Dashboard:** your verification counts, verdict split, context tokens saved, average run time, quick verify box, recent runs, connected repositories and system status (GitHub, model, tokenizer).
- **Verify:** paste a pull-request or commit link and choose a token budget (500-2,000). A repository link connects the repository instead.
- **Repositories:** connect a GitHub repository, list its open / closed / all pull requests, filter them, and verify one with a click.
- **History:** every run, with search and verdict / status filters.
- **Verification page:** live 8-stage progress, the verdict and support, each juror's vote and reason, token budget use, model usage, the files sent to the model, the patch and the log. Copy a text summary, download the JSON, or verify again.
- **Messages:** what visitors sent through Contact; mark read or reply by e-mail.
- **Settings:** display name, password change (signs out other sessions), default token budget and theme.

## 3. Interpreting Token Budgets & Compression
- **Token Budget:** Maximum tokens allowed for retained evidence (`token_budget`). Protected chunks (changed functions, guards, exceptions) are prioritized first.
- **CONFIG_C (`C_semantic_knapsack_lossless`):** Selects optimal evidence via Exact 0/1 Knapsack without modifying chunk text.
- **CONFIG_D (`D_syntax_aware_compression`):** Applies conservative whitespace/comment compression on non-protected chunks in Stage 5 with post-compression syntax validation and automatic fallback on uncertainty.
- **Multi-Bundle Rejection:** If protected chunks alone exceed `token_budget` and split into multiple sub-bundles, the single-bundle downstream pipeline fails cleanly with `UNSUPPORTED MULTI-BUNDLE RECOVERY` rather than silently dropping protected evidence.
