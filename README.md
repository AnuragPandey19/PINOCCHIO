# PINOCCHIO

PINOCCHIO looks at a GitHub pull request and gives an **advisory** verdict on whether the fix is real: **ACCEPT**, **REJECT**, or **no verdict**. It is early-stage and advisory: it helps a reviewer decide where to look first. It does not replace review.

For each pull request you get:

- the verdict, which rule made it, and what is known about how often that rule is right;
- the opinions of four narrow model reviewers (intent, correctness, overfitting, edge cases) and a rule-based patch check;
- the related code found in the repository, within a token budget you choose, with what was left out;
- a printable report (save it as PDF from the browser) and a JSON download.

Everything runs on your own machine with your own model (we use Qwen3-14B in LM Studio on a 6 GB laptop GPU). A run takes about 1–2 minutes.

## How it works

1. **Fetch.** The pull request's diff, issue text and CI status, and a snapshot of the repository at the base commit.
2. **Find the related code.** The code is split into pieces with tree-sitter. The change and its tests are always kept; other pieces are ranked by keyword match (BM25) and a knapsack optimiser keeps the most useful ones inside your token budget. These are shown **to you**, next to the verdict.
3. **The jury.** Four model reviewers read the **patch and the issue** and each vote SUPPORT, OPPOSE or UNCERTAIN with a confidence.
4. **Decide.** Rule A (the default): average the signed confidences; above 0 is ACCEPT, below 0 is REJECT, exactly 0 or all reviewers unsure is no verdict. If the model did not answer for a reviewer, there is no verdict.
5. **Record.** Every stage, timing, opinion and the evidence are stored with the run.

Why the jury reads only the patch: in the v4 check below, giving the reviewers the budgeted code as well did not make verdicts better. The budget step now decides what you are shown, not what the model reads.

## Results

The **v3 numbers are frozen** (release [`v3.0-final`](../../tree/v3.0-final)) and are not changed by v4. **v4 numbers** are new measurements, on different data, and are not comparable with them.

| | Measured on | Result |
|---|---|---|
| v3 | 300 labelled test patches, rules frozen before the run | AUC 0.641 (95% CI 0.581–0.699); Rule A right 102 of the 150 times it decided; Rule B right 193 of 300; the live 0.40/0.70 thresholds right 155 of 271 |
| v4, jury reads the patch | 30 Defects4J tool patches, 8 Dec 2026 | AUC 0.698; Rule A decided 15 of 30 and was right 10 of those 15; median 51 s |
| v4, jury also reads the code | same 30 patches | AUC 0.605 (2 runs failed); difference to patch-only 95% CI −0.232 to +0.087, so no clear difference at this size, and about 3× slower |
| v4 ranking check | 4 real pull requests, model off | keyword ranking 0.1–0.2 s vs. embeddings + reranker 15–22 s, picking related code at least as well; a small sample, not a measured result |

In plain words: when it gives a verdict it is right about two times in three, and it often gives none. The score is not a calibrated probability.

## Quick start (Windows)

You need **Python 3.11 or 3.12**, **[LM Studio](https://lmstudio.ai/)** with a model loaded, and preferably a **GitHub token** (a read-only personal access token; without one GitHub allows 60 requests an hour).

1. **Set up once**, in PowerShell in this folder:
   ```powershell
   .\scripts\setup_windows.ps1
   ```
   If Windows says running scripts is disabled, use `powershell -ExecutionPolicy Bypass -File .\scripts\setup_windows.ps1` instead (it changes nothing permanently). Setup creates the app's database in `data\`.
2. **Settings.** Copy `.env.example` to `.env` and set at least:
   ```
   PINOCCHIO_LLM_MODEL=qwen/qwen3-14b        # the exact name LM Studio shows
   PINOCCHIO_GITHUB_TOKEN=ghp_...            # optional but recommended
   ```
   `.env` is never committed. `start_pinocchio.bat` already points the app at LM Studio (`http://127.0.0.1:1234/v1`).
3. **Start LM Studio**, load the model and start its local server.
4. **Double-click `start_pinocchio.bat`.** It starts the backend and opens the site. Create an account (it lives only on this machine).
5. Open **Settings → System**. It checks the model server, the GitHub token, the tokenizer and the data folder, and says how to fix anything that is wrong.
6. Paste a pull-request link on **Verify**, for example `https://github.com/apache/commons-lang/pull/1919`.

After updating the code, close the "PINOCCHIO backend" window and start it again: a running server keeps the code it started with.

**Your account.** Settings shows your **sign-in activity** (sign-ins, failed passwords, sign-outs, password changes, with address and browser; only you see it, kept 90 days) and lets you **delete your account**. Deleting removes your account, linked GitHub account, repositories, labels, projects you own alone and your runs outside projects; runs you started in other people's projects stay with the project, shown as a deleted user. If you own a project with other people in it, hand it over first (project page, People tab, Make owner). Downloaded code in the server's cache folders (`data\repos`, `data\gateway`) is not removed.

**Run it in the background (tray icon).** Instead of the .bat file you can start `.venv\Scripts\pinocchio-tray.exe` (or `.venv\Scripts\pythonw.exe -m pinocchio.tray`). It starts the same server with no window and puts a purple **P** next to the clock. Its menu opens the site, shows whether the server and the model are answering, restarts the server, opens the server log (`data\logs\server.log`) and quits. Tick **Start with Windows** in the menu and it starts at every sign-in. LM Studio starts itself if you turn that on in LM Studio's own settings. After a code update, choose **Restart server** in the menu.

On Linux or macOS: `./scripts/setup_unix.sh`, then `.venv/bin/python -m uvicorn pinocchio.web.app:app --port 8000`.

**Notifications:** PINOCCHIO can tell you when a run finishes while its tab is in the background. That needs three permissions: the site (the browser asks), the browser, and Windows (Settings → System → Notifications → your browser on, Do not disturb off). Settings → Preferences has a "Send a test notification" button that says which one is missing.

## From a terminal

Setup also installs a `pinocchio` command (run it as `.venv\Scripts\pinocchio`, or activate the virtual environment first):

```powershell
pinocchio check                                        # is this machine ready?
pinocchio login                                        # save a GitHub token (asked for, hidden)
pinocchio verify apache/commons-lang/pull/1919         # verdict in about 1-2 minutes
pinocchio verify <link> --budget 1000 --json           # machine-readable result
pinocchio verify <link> --user anurag                  # also show the run in that account's History
```

Exit codes: 0 ACCEPT, 1 REJECT, 2 no verdict, 3 failed. The website and the command share the data folder and take turns with the model, so they never call it at the same time.

## Settings that change behaviour

| Variable | Default | Options |
|---|---|---|
| `PINOCCHIO_DECISION_RULE` | `rule_a` | `rule_b` (anything not above 0 is REJECT), `support_share` (the v3 web thresholds). Defined in `src/pinocchio/core/decision/rules.toml`. |
| `PINOCCHIO_JURY_CONTEXT` | `patch` | `evidence`: the jury also reads the related code (experimental; not better in v4, about 3× slower). |
| `PINOCCHIO_RETRIEVAL` | `bm25` | `full`: adds embeddings and a re-ranking model (about 150 MB download); `off`: no ranking. |
| `PINOCCHIO_DATA_DIR` | `data` | Where accounts, runs and downloaded repositories are kept. |
| `PINOCCHIO_LEGACY_API` | off | `1` turns on the old v3 API, which has **no sign-in**. Local research scripts only; never on a server others can reach. |
| `PINOCCHIO_GITHUB_CLIENT_ID`, `PINOCCHIO_GITHUB_CLIENT_SECRET`, `PINOCCHIO_SECRET_KEY` | unset | **Sign in with GitHub.** Required before other people use the server: new accounts are then made with GitHub only, and everyone reads pull requests with their own GitHub access (the server's token is never lent). Unset: password sign-up and the server's token, for one person on 127.0.0.1. Register a GitHub App with callback `http://127.0.0.1:8000/api/portal/auth/github/callback`; the secret key encrypts stored GitHub tokens. See `.env.example`. |
| `PINOCCHIO_ADMINS` | nobody | Comma-separated usernames. Admins have no run limit; everyone else may have 5 runs waiting. |
| `PINOCCHIO_TRUST_PROXY` | off | `1` only behind a reverse proxy: sign-in and sign-up limits then count the visitor's address from `X-Forwarded-For`. |
| `PINOCCHIO_API_DOCS` | off | `1` shows `/docs` and `/openapi.json`. |

`.env.example` also lists older research settings; the app does not need them.

## Known limits

- Accuracy, above: use the verdict as a pointer, never as an approval.
- Evaluated mostly on Java repair patches (Defects4J); real pull requests written by people are a different problem and were checked only on a handful of examples.
- The reviewers' prompt does not tell the model how to cite the patch, so the old evidence-grounding vote is meaningless when the jury reads the patch alone; the patch check is shown instead. Fixing the prompt needs a new measurement.
- The budget step favours many small pieces of code over a few whole functions, and protected pieces can overlap (the same lines shown and counted twice).
- One model call at a time, by design: several runs wait their turn (see the Queue page). A run takes 1–2 minutes on a laptop GPU.
- A run in progress when the server is restarted stays "Running" in History.
- v3's research command line is now `pinocchio-research` (needs `setup_windows.ps1 -Dev`).

## Running the tests

```powershell
.\scripts\setup_windows.ps1 -Dev    # once: adds the test and research tools
.\scripts\run_tests.ps1             # 1048 tests at the time of writing
```

## How the code is organised

| Folder | What is in it |
|---|---|
| `src/pinocchio/web/` | The website and HTTP API (FastAPI), sign-in, the single-page site |
| `src/pinocchio/core/` | The pipeline, database, decision rules, setup check |
| `src/pinocchio/ingest/` | Reading a PR from GitHub, parsing diffs and code (tree-sitter) |
| `src/pinocchio/retrieve/` | Finding and ranking related code: BM25 by default; embeddings + FAISS and a reranker optional |
| `src/pinocchio/budget/` | Token counting (tiktoken cl100k), scoring, the knapsack, compression |
| `src/pinocchio/jury/` | The model reviewers, their model clients, the patch check |
| `tests/` | Tests for the product |
| `research/` | Experiments, the paper's scripts and results (including the v4 measurements), and their tests. The product never imports this. |
| `paper/` | The conference paper (describes v3) |
| `docs/` | Guides and reports, mostly from v3; `docs/MOVE_MAP.md` maps v3 files to v4 |
| `examples/` | A small demo repository and patch |

## Licence

MIT. See `LICENSE`.
