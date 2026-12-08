# Token Optimizer — Troubleshooting & FAQ

This document addresses common edge cases, error conditions, and operational questions.

---

## 1. Common Issues and Resolutions

### `GrammarUnavailableError: Tree-sitter grammar for 'java' is not installed`
- **Cause:** Calling `parse_file(...)` on Java, JavaScript, TypeScript, or C/C++ source code when the optional Tree-Sitter grammars are not installed.
- **Solution:** 
  - Install the optional grammar wheels:
    ```bash
    pip install -e ".[treesitter]"
    # or
    pip install -e ".[full]"
    ```
  - Note: Python AST parsing never requires Tree-Sitter and works natively out of the box.

---

### `OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW` Returned
- **Cause:** The essential patch diff or protected assertions require more tokens than the requested budget ceiling.
- **Behavior:** The optimizer will **NEVER** silently drop protected chunks. Instead, it retains all protected items and reports `status = PROTECTED_EVIDENCE_OVERFLOW`, `is_compliant = False`, and exact `overflow_tokens`.
- **Resolution:**
  - Increase the requested budget (`token_budget = 500`).
  - Enable dynamic budget escalation if permissible.
  - Inspect `outcome.overflow_tokens` to understand the deficit.

---

### `OptimizationOutcome.compression_details` shows `chosen_representation: "original"`
- **Cause:** Compressing a very short function (e.g. `def f(): pass`) or already-minimal snippet produced more tokens (due to docstring/ellipsis formatting) than the original code.
- **Behavior:** The optimizer safely evaluates both forms, rejects the larger compressed version, and retains the smaller original code.
- **Resolution:** No action needed; this is expected behavior protecting against inflation.

---

### Web UI Fails to Launch (`ImportError: No module named 'fastapi'`)
- **Cause:** Attempting to start the testing web interface without web dependencies installed.
- **Solution:**
  ```bash
  pip install -e ".[app]"
  # or
  pip install -e ".[full]"
  ```

---

### `RuntimeError: PINOCCHIO downstream verification requested but PINOCCHIO is not installed`
- **Cause:** Calling `verify_patch_end_to_end()` in `TokenOptimizerPipelineConnector` in a standalone environment without the full PINOCCHIO evaluation jury.
- **Solution:** In standalone mode, use `TokenOptimizer.optimize_files(...)` or `TokenOptimizer.optimize_chunks(...)`. To integrate custom downstream verifiers, implement `BaseDownstreamVerifier`.
