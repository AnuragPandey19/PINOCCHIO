# PINOCCHIO v4: notes for Claude Code

## Who and how
- Owner: Anurag Pandey. PINOCCHIO is being built as a real product. Keep college and mentor names out of the product, README and site.
- Explain in plain language with small examples. Be direct, push back when something is wrong or not worth it. English.
- Watch for scope creep: build only what was agreed.
- Planning and code review happen in a separate claude.ai chat. You (Claude Code) mostly **run things on Windows**:
  setup, tests, git, scripts. Do exactly what the prompt asks. If something unexpected happens, stop and report.
- After each finished piece of work, report in four parts: **What you did / Why / Problems found / What I need to do next.**

## Hard rules
- **Never read, print, copy or log `.env`.** It holds keys. Use `.env.example` for variable names.
- **Never commit secrets:** `.env`, `data/` (the app database holds password hashes), `*.db`, `keys/`. Run `git status` before every commit.
- **No `Co-Authored-By` or any Claude attribution lines in commits or PRs.**
- **Ask before deleting anything.** Prefer moving old files to `..\_old_versions\`.
- **Never invent results.** v3 paper numbers are frozen (AUC 0.641 CI 0.581-0.699; Rule A 102/150; Rule B 193/300;
  pipeline 155/271; 7,791 patches; median 72 s; 867 prompt + 322 output tokens). Any v4 number must be newly measured,
  labelled "v4", and kept separate.
- **Only one model request at a time** (LM Studio, Qwen3-14B at http://127.0.0.1:1234/v1, RTX 3050 6 GB). Never in parallel.
- `..\PINOCCHIO_v3` is **frozen** (git tag `v3.0-final`). Never modify it.

## Running things
- Setup: `powershell -ExecutionPolicy Bypass -File .\scripts\setup_windows.ps1 -Dev`
- Tests: `powershell -ExecutionPolicy Bypass -File .\scripts\run_tests.ps1`
- **Clear `PYTHONPATH` first** (`$env:PYTHONPATH = ''`). Some terminals still point it at v3, and then v3's code
  gets loaded instead of v4's. Check with: `.venv\Scripts\python.exe -c "import pinocchio; print(pinocchio.__file__)"`
- App: double-click `start_pinocchio.bat` (LM Studio first). Rules-only mode: `set PINOCCHIO_LLM_PROVIDER=off` before starting.
- Tests never write into the real `data\` folder: `tests/conftest.py` points `PINOCCHIO_DATA_DIR` at a temp folder.

## Layout
- `src/pinocchio/` is the product: `web/` (FastAPI + site.html), `core/` (pipeline, storage, decision), `ingest/` (GitHub, AST,
  widening), `retrieve/` (BM25, embeddings, FAISS, RRF, rerank), `budget/` (tokens, scoring, knapsack, compression),
  `jury/` (LLM jury + model clients).
- `research/` holds the experiments, benchmark, calibration, paper scripts, and research tests. **Product code never imports it.**
- `docs/MOVE_MAP.md` says where every v3 file went.

## Baselines (8 Dec 2026)
- Tests after v4.1 stage D #21: 1140 passed, 3 skipped, 1 deselected (one skip is the T8 key file, deliberately absent).
- PR https://github.com/apache/commons-lang/pull/1919 at budget 1500:
  - rules-only: v3 gave ACCEPT 1.00; since 2.2 it is ABSTAIN 0.0 "model not used for 4 of 4 reviewers".
    Tokens: v3 42,248 -> 1,469 (characters/4 estimate); since 2.4a 33,363 -> 1,490 (real cl100k count), 3 protected
  - model gives ACCEPT (4 support, grounding uncertain); since 2.3 decided by Rule A, jury score +0.875
- Details: `..\_v4_baseline\`. Quick pipeline check without the website (model off, temp data folder):
  `.venv\Scripts\python.exe scripts\check_pr.py [PR-URL] [BUDGET]`

## Decisions made
- Wire the real retrieval stack into the one pipeline, so relevance scores are real. Keep simple priorities as the fallback,
  and **measure** with versus without retrieval (v4 numbers) before keeping it.
- Remove the escalation (Tier 1->2->3) claim from the product. Tier 1 AUC 0.494 is chance level.
- Default decision rule: Rule A, with Rule B and the live thresholds (0.40/0.70) selectable by name in one config file.
- Retrieval default bm25 (9 Dec 2026): 4-PR model-off check, full 15.6-22.4 s vs bm25 0.08-0.24 s, bm25 picked related
  code at least as well; small sample, not a measured result.
- 10 Dec 2026 security: the v3 API had no sign-in (any caller could read all runs, read code fetched with the owner's
  token, start runs) and CORS allowed any origin. Now off unless PINOCCHIO_LEGACY_API=1; CORS removed. Full security
  review of sign-in, sessions and limits is due before stage D.
- GitHub sign-up required (10 Dec 2026): with GitHub sign-in configured, new accounts are GitHub-only and every GitHub
  call uses the person's own token; the server's token is never lent. Unconfigured = single-operator install on
  127.0.0.1. Admins (PINOCCHIO_ADMINS, optional) have no run limit; others 5 runs waiting.
  Google sign-in dropped.
- Contact form and Messages inbox removed (10 Dec 2026, owner's decision): Contact page links to e-mail and GitHub
  issues; old portal_messages rows are left in place.
- Tray app (12 Dec 2026): pinocchio-tray runs the server hidden with the launcher's settings, logs to
  data/logs/server.log, optional Start with Windows (HKCU Run). start_pinocchio.bat stays. Laptop hosting:
  pinocchio.surfvigil.com via Cloudflare Tunnel 'laptop' (Windows service) to http://127.0.0.1:8000;
  PINOCCHIO_PUBLIC_URL and PINOCCHIO_TRUST_PROXY=1 set in .env.
- Delete account (12 Dec 2026): blocked while owning a project with other members (hand over via Make owner) or while
  a run is going; deletes everything of the person except runs in other people's projects, which stay as '(deleted)'.
  Sign-in activity: sign-ins/failures/sign-outs/password changes, own view only, 90 days.

## Status
- Phase 0 (audit) is done. Phase 1 (restructure, zero behaviour change) is done and verified.
- Phase 2 (fix the known gaps) DONE 9 Dec 2026. Done: 2.1 data folder + test hygiene (commit e1aea7d);
  2.2 visible fallback: no model -> ABSTAIN with the reason, opinions store is_fallback/model_name/fallback_reason;
  2.3 decision rules in src/pinocchio/core/decision/rules.toml (rule_a default, rule_b, support_share), chosen by
  PINOCCHIO_DECISION_RULE; each run stores decision_rule + rule_score; the site shows the rule and labels v3 numbers;
  2.4a real cl100k token counts (3ce386e); 2.4b labels from the diff's line numbers (a40cc5b); 2.4c relevance (2542076);
  2.5 clean-up: /api/evaluation moved to research/pinocchio_research/t8_lab, version 4.0.0.dev0 (was "v8.2"),
  reranker kept in memory, tests/unit/test_layout.py enforces "product never imports research".
  2.6 measurement (in progress): frozen manifest research/experiments/v4_step6/manifest.json (15 correct + 15 overfitting
  Defects4J Lang/Math APR patches, rebuilt as diffs against their buggy source). Run research/scripts/step6_run.py
  (patch_only vs full_v4, ~60 model calls, resumable), then step6_summary.py. Results are v4 numbers only.
  RESULT (run 8 Dec 2026, research/experiments/v4_step6/runs.jsonl + summary.json):
    patch_only: AUC 0.698, Rule A decides 15/30, right 10/15, median 51 s, 0 failures
    full_v4:    AUC 0.605, Rule A decides 26/28, right 16/26, median 161 s, 2 failures (protected > 1500 budget)
    AUC difference full - patch_only: 95% CI [-0.232, +0.087] -> no evidence that code to the jury helps.
    Cause seen in the jurors' reasons: evidence is the BUGGY version's code and tests, which the jury treats as the
    contract, so behaviour-changing fixes look like violations (e.g. Math 5 testReciprocalZero expects old NaN).
    Also: the evidence-grounding check votes SUPPORT when claims are grounded, even claims against the patch.
  DECIDED 9 Dec 2026 (owner chose option 1): PINOCCHIO_JURY_CONTEXT=patch by default (jury reads the patch alone);
  evidence is still extracted, budgeted, stored and shown; =evidence is opt-in, labelled experimental. In patch mode
  evidence over budget no longer fails the run. Do NOT tune the prompt on these 30 patches (now a test set).
  Open question for Phase 3: retrieval 'full' costs ~24 s per run but now only ranks code for display; maybe default bm25.
- v4.0.0 released 10 Dec 2026 (main = tag v4.0.0 = ca6865e). v4.1 work on branch v4.1, one feature at a time; plan stages
  A-G: A local (9 labels, 8 search, 19 group-by-file, 10 compare rules, 12 notify, 16 queue, 18 CLI) DONE, B projects
  (3, 4) DONE, C GitHub sign-in (1, 22) DONE, D deploy: D1 security hardening DONE, 21 activity + delete account DONE, then 14, 17, 15 (Docker last: hosting is on the laptop), E inside GitHub (2, 5, 6, 7), F polish (11, 13, 20),
  G design pass (after all features): agree a design direction first, then restyle every page consistently (home,
  dashboard, verify, run, report, history, queue, projects, settings). No piecemeal restyling before then.
- Data note: Multi_Benchmarks.zip has 1,238 duplicate patch texts (of 7,791) and unreliable bug numbers for overfitting
  patches; the v3 APR test set has 10 duplicate texts (1 with conflicting labels). v3 numbers stay frozen.

## Known bugs carried over from v3 (Phase 2 fixes)
- (fixed in 2.2) No model -> rule-based ACCEPT labelled "model". Also fixed: missing `import re` crashed every run without a repository.
- If the combined model call fails, each of the 4 jurors retries the model on its own (up to 5 calls; with a 600 s timeout a
  hung server can stall a run for ~50 min). Not yet fixed.
- (fixed in 2.4c) Relevance was constant and no label had a prior, so only chunk size drove the knapsack. Now
  R = BM25 -> embeddings (top 300) -> RRF -> cross-encoder (top 50), retrieve/relevance.py; PINOCCHIO_RETRIEVAL=
  full|bm25|off (tests use bm25). Which models really ran is stored in the stage trace. Not yet measured (step 6).
- (fixed in 2.4a) Evidence was sized with characters/4 (about 27% too high on PR #1919); now real cl100k counts.
- (fixed in 2.4b) Protected evidence was guessed from names: on PR #1919 all 3 protected chunks were wrong (first function in
  the file; `writeStaticField` "contains" test; first function of the test file). Now labels come from the diff's line
  numbers (src/pinocchio/retrieve/labels.py). Changes outside functions (e.g. changes.xml in PR #1918, 78k tokens in v3)
  are a small window, never a whole file; windows are protected only in code files (a changelog edit is context).
  At most 3 tests are protected (touched first, then smallest); PR #1918 touches 9 tests.
- (fixed in 2.3) The site advertised Rule A's 68% but decided with 0.40/0.70. A test (research/tests/unit/
  test_product_rules_match_research.py) keeps product Rule A/B identical to the research rules behind the v3 numbers.
- A protected chunk bigger than the budget still fails the run with no suggestion (now rarer; Phase 3 'suggested budget').
- Every verify stores a new repository copy.
- Account deletion does not remove downloaded code in data/repos and data/gateway (shared cache); needs a
  cache-cleanup design.
- ruff and mypy have never been run, so CI runs tests only.
- Retrieval contacts Hugging Face on every run even when the models are cached (offline may be slow or fail).
- Escalation (Tier 1->2->3): the product never claimed it (only v3 slides/paper); the code is research-only.
- Jury prompt never tells the model the patch's evidence id ('patch_diff'), so in patch-only mode the grounding audit marks
  every claim unsupported (stored vote OPPOSE, counted only by support_share). Shown instead: the patch check
  (jury/patch_check.py). Fixing the prompt needs a new measurement.
- Budget step fills the budget with many tiny pieces (score per token favours them; median 15-22 tokens). Display only,
  since the jury reads the patch alone. Possible display fix: group picked pieces by file.
- Protected evidence can overlap: on commons-lang #1919 the test window 756-777 and the test function 767-785 share lines
  767-777, so ~11 lines are shown twice and counted twice in the budget (765 tokens for ~550 of distinct code). Fix in
  retrieve/evidence.py by merging or trimming overlapping protected pieces; changes token numbers, so re-check the baselines.
- (fixed 12 Dec 2026) Runs interrupted by a server restart stayed RUNNING forever (the model line is in memory). Now
  run_owners records each run's owner process and fail_orphaned_runs() at startup marks PENDING/RUNNING runs FAILED
  when the owner is gone; runs owned by a live process are left alone.
- On a project page, the Verify box's 'a whole repository' shortcut connects the repo to your personal list, not the
  project (use the project's Repositories card).
