# Testing and Validation

## 1. Running Tests
```powershell
.\scripts\run_tests.ps1
```
(Or on Linux/macOS: `bash scripts/run_tests.sh`)

Individual suites:
```bash
pytest TokenOptimizer_Developer_Edition/tests -q
pytest PINOCCHIO/tests -q
```

## 2. Test Structure
- `TokenOptimizer_Developer_Edition/tests/`:
  - `unit/`: Phase 2.1–2.3.2 knapsack/policy/quantization, Phase 3.1 protected syntax, Phase 3.2/3.2.1 safe compression & ASI/token boundaries, Phase 3.3/3.3.1 language handling & independent Tree-Sitter initialization, CLI, API, parsers.
  - `integration/`: `test_end_to_end_optimization.py`.
  - `regression/`: `test_forensic_defects.py`, `test_known_defect_regressions.py`.
  - `stress/`: `test_reliability_and_stress.py`.
- `PINOCCHIO/tests/`:
  - `unit/`: Ingestion, retrieval, calibration, decision policy, jury, security isolation (`test_t8_security_isolation.py`), OKF/runtime.
  - `test_final_integration_checks.py`: Stage 4 governed knapsack, multi-bundle rejection, single-bundle recovery, Demo 1 counterexample, API 404/edge cases.
  - `test_full_stack_e2e.py`: Full FastAPI + SQLite + pipeline end-to-end workflow.

## 3. Previously Reported Release Results (`../../archive/v2_4_release/test_results/FINAL_INTEGRATION_TEST_RESULTS.json`)
Recorded on Windows 11 (`Python 3.11.15`, `pytest 9.1.1`) prior to portable packaging:
- **TokenOptimizer_Developer_Edition:** `320 passed, 0 failed, 0 skipped, 0 deselected` (`26.97s`, JUnit: `../../archive/v2_4_release/test_results/junit_token_optimizer_final.xml`).
- **PINOCCHIO:** `382 passed, 0 failed, 1 skipped, 1 deselected` (`383` JUnit tests, `384` collected, `108.06s`, JUnit: `../../archive/v2_4_release/test_results/junit_pinocchio_final.xml`).
  - **Skipped (1):** `tests.unit.test_t8_security_isolation::test_symlink_access_to_sealed_oracle_blocked` (Windows requires elevated privileges for symlink creation).
  - **Deselected (1):** `tests/unit/test_okf_and_runtime.py::test_live_openrouter_call_opt_in` (excluded by `pyproject.toml` `addopts = "-m 'not live and not live_llm'"`).
- **Combined Definition:** `total_executed = total_passed + total_failed + total_errors = 702` (excludes skipped and deselected).

## 4. Clean-Room Release Verification
Independent extraction, installation, backend startup, health/Swagger/frontend checks, offline demo, and test execution from `PINOCCHIO_v2_4_FINAL_RELEASE.zip` in an unrelated temporary directory are recorded with explicit `PASS` / `FAIL` / `NOT VERIFIED` / `BLOCKED` statuses in [RELEASE_AUDIT.md](../../archive/v2_4_release/RELEASE_AUDIT.md).
