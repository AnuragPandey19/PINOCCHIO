# PINOCCHIO v3 - integrated system

v3 = the v2.4 platform + the mid-sem GitHub gateway + a model jury that talks to
your own model server, with the audit's urgent fixes applied. Built 4 Dec 2026.

## What changed from v2.4

| Area | v2.4 | v3 |
| --- | --- | --- |
| GitHub input | separate `ingestion/` client, not used by the web app | mid-sem gateway in `PINOCCHIO/src/pinocchio/gateway/`, wired in via `POST /api/gateway/fetch` |
| Repository context | uploaded zip only | whole project at the PR's base commit (one download), narrowed to changed files + related tests + same-folder sources |
| Jury model | none (`llm_callable=None`), rules only | your model server via `PINOCCHIO_LLM_*` settings; rules only when none is set, and the trace says so |
| CI status given to the jury | hardcoded `"PASS"` | real GitHub CI results (FAIL / PASS / PENDING) or `UNKNOWN` |
| Stage 7 probability | vote share labelled `ISOTONIC` | same vote share, labelled `UNCALIBRATED` |
| Jury token counts | `len(text) // 4` estimate (and divided by 4 twice) | the server's own usage report; missing stays missing |
| Tokenizer | silently fell back to an estimate | mode recorded in every Stage 4 trace; `PINOCCHIO_REQUIRE_EXACT_TOKENIZER=1` makes the fallback an error |
| Simulated evaluation scripts/reports | in `scripts/` and `output/` | moved to `PINOCCHIO/archive/simulated_v2_4/` with a README; warning banners on docs that quote them |

## Folder layout

```
PINOCCHIO_v3/
├── README.md                       start here (this file)
├── docs/README_v2_4.md             the v2.4 readme (setup commands still valid)
├── requirements-runtime.txt        pinned Python packages
├── scripts/                        setup_windows.ps1, run_backend.ps1, run_tests.ps1 ...
├── config/.env.example             backend settings template
├── PINOCCHIO/                      the patch verifier (Python package)
│   ├── .env                        YOUR settings: model server, key (never shared)
│   ├── src/pinocchio/
│   │   ├── gateway/                GitHub gateway (from mid-sem) + bridge.py (v3)
│   │   ├── llm/                    model clients: custom.py (your server), gemini, nvidia
│   │   ├── benchmark/              v3 experiment: normalise, dataset, runner, metrics
│   │   ├── jury/                   5-role evidence jury
│   │   └── api/                    FastAPI app, 8-stage pipeline (services.py)
│   ├── scripts/
│   │   ├── check_llm.py            one test request to your model
│   │   ├── run_patch_eval.py       the experiment (resumable)
│   │   └── summarize_patch_eval.py scores + baselines -> summary.md
│   ├── data/Multi_Benchmarks.zip   7,794 labelled patches
│   ├── experiments/results/        one folder per experiment run
│   ├── tests/                      unit/, gateway/ (v3), benchmark/ (v3)
│   ├── docs/gateway/               Gateway_Build_Guide.txt (how the gateway was built)
│   └── archive/simulated_v2_4/     QUARANTINED simulated scripts + reports - do not cite
├── TokenOptimizer_Developer_Edition/   knapsack + compression package (unchanged)
├── docs/
│   ├── guides/                     the v2.4 guides (install, API, architecture ...)
│   ├── architecture/, modules/     deep-dive docs
│   └── research/T8/                manifests the tests need - do not move
├── examples/                       demo scripts and sample input/output
└── archive/v2_4_release/           v2.4 release audit, checksums, old test results
```

## Set up your model server

1. Copy `PINOCCHIO/.env.example` to `PINOCCHIO/.env`.
2. Fill in `PINOCCHIO_LLM_BASE_URL` (usually ends in `/v1`), `PINOCCHIO_LLM_MODEL`, and `PINOCCHIO_LLM_API_KEY` if your server needs one.
3. Check it: `python PINOCCHIO/scripts/check_llm.py` (or `--list` to see model names).

## Verify a GitHub pull request

Start the backend as before (`scripts/run_backend.ps1`), then:

```
POST http://127.0.0.1:8000/api/gateway/fetch
{"url": "https://github.com/OWNER/REPO/pull/123", "token_budget": 2000}
```

The reply lists the files chosen as context (with reasons), the CI status and any
warnings; the assessment then runs through Stages 1-8. `GET /api/gateway/status`
shows whether a GitHub token and a model are configured.

## Tests

`PINOCCHIO`: 607 passed, 4 skipped (tokenizer vocabulary not downloadable in the
build environment), 1 deselected (live LLM, opt-in); `test_t8_manifest_integrity.py` needs the tokenizer vocabulary to load and runs on a machine that has it. `TokenOptimizer`: 320 passed.
New in v3: `PINOCCHIO/tests/gateway/` (gateway, model clients, bridge, end-to-end).

## Website

Start the backend (`scripts/run_backend.ps1`), then open **http://127.0.0.1:8000/**.
The public pages (home, how it works, About, Contact) need no account. Create an account,
then use the dashboard: connect a GitHub repository, click **Verify** on a pull request
(or paste a PR link) and watch the verdict page fill in. Also: history with filters,
copy / download a result, settings (profile, password, default token budget, theme) and a
Messages page for what visitors send through Contact (stored locally, never e-mailed).
The whole site is one file, `PINOCCHIO/src/pinocchio/api/static/site.html`, so there is
no Node.js build step. The old React dashboard (`frontend/`) was removed in v3; the old
`/portal` link redirects to the dashboard.
For your own local model set, in the same PowerShell window before starting the backend:

```
$env:PINOCCHIO_LLM_BASE_URL="http://127.0.0.1:1234/v1"
$env:PINOCCHIO_LLM_MAX_TOKENS="1024"
```

## Results (December 2026)

- 300 leakage-controlled, size-matched Defects4J patches judged by Qwen3-14B (local):
  AUC 0.641 (95% CI 0.581-0.699); Rule A decides 150/300 and is right on 102/150 (68.0%).
  Run: `PINOCCHIO/experiments/results/e1_qwen-qwen3-14b_patch-only-v2_d2_apr_s42_150p/`,
  frozen decisions: `PINOCCHIO/experiments/FROZEN_DECISIONS.md`.
- Live pull requests (apache/commons-lang #680, #1912) verified end to end from the portal.
- Reports: `docs/reports/`; conference paper (Springer LNCS): `paper/`
  (`scripts/make_paper_numbers.py` regenerates every number in it).
- 653 automated tests pass.

## Not done yet

- Accuracy against the token budget (the "budget-aware" curve) has not been measured.
- Stage 7 has no fitted calibrator; the score shown is uncalibrated.
- Tier 1 (static overfitting detector) has no signal (AUC 0.486 on all patches, 0.494 on the test sample) and is still in the code.
- A failed CI check is evidence for the jury, not a hard reject rule.
