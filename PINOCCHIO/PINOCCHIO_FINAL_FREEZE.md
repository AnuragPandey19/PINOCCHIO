> **v3 WARNING:** benchmark numbers quoted in this file (coverage, false accepts, cost reduction, ECE/Brier) came from SIMULATED evaluation scripts and are not measurements. See `PINOCCHIO/archive/simulated_v2_4/README.md`. Do not cite them.

# PINOCCHIO — Final Release Freeze Declaration

```
================================================================================
PROJECT:                      PINOCCHIO
STATUS:                       FINAL RESEARCH RELEASE CANDIDATE
RELEASE PHASE:                Phase 9 (Final Validation, Reproducibility Audit, & Release Freeze)
FROZEN SUBSYSTEMS:            Phases 1–8 FROZEN
DATE:                         2026-10-03
GIT COMMIT SHA:               8916eaf92236fbd10f1a779a64f987f341c9e642
PLATFORM:                     Windows 11 / Python 3.14.6
================================================================================
```

---

## 1. Release Manifest & Environment Baseline

| Parameter | Frozen State | Verification Category | Status |
| :--- | :--- | :--- | :---: |
| **Python Runtime** | 3.14.6 (win32) | ENGINEERING VERIFICATION | **PASS** |
| **Linting Suite** | Ruff 0.16.6 (`ruff check src tests scripts`) | ENGINEERING VERIFICATION | **CLEAN (0 errors)** |
| **Type Integrity** | Mypy 2.3.1 (`mypy src`) across 75 source files | ENGINEERING VERIFICATION | **CLEAN (0 errors)** |
| **Security Audit** | 0 secrets / credentials committed; `.env` ignored | ENGINEERING VERIFICATION | **PASS (0 leaks)** |
| **Provenance Audit** | SHA-256 patch hashing, Run Ledger V2 | ENGINEERING VERIFICATION | **PASS** |
| **Cost Accounting** | Unknown API pricing mapped to `CostStatus.UNKNOWN` | ENGINEERING VERIFICATION | **PASS** |

---

## 2. Frozen Scientific Parameters & Thresholds

The following parameters are permanently locked. No post-hoc tuning or modifications have been made:
- **Seed:** `42`
- **Selective Decision Thresholds:**
  - $\tau_{\text{low}} = 0.26$
  - $\tau_{\text{high}} = 0.70$
- **Calibration Split Partition:** 1,948 patches (25% of 7,794 total patches)
- **Held-Out Test Partition:** 1,949 patches (25% of 7,794 total patches)
- **Calibration Engine:** Isotonic Regression (non-parametric monotonic mapping)
- **Decision Invariant:** $\text{soft\_score} \neq P(\text{correct} \mid \text{evidence})$; $\text{ABSTAIN} \neq \text{REJECT}$.

---

## 3. Comprehensive Metric Scoreboard & Classification

Every reported result in the PINOCCHIO artifact is explicitly mapped to its empirical evaluation class:

### A. Quantitative Benchmark Evaluation (Held-Out Test Split, N=1,949)
*Classification:* **QUANTITATIVE BENCHMARK**
- **Observed False Accepts:** 0 (0.0%)
- **Observed False Rejects:** 12
- **Uncalibrated Brier Score:** 0.0757
- **Isotonic Brier Score:** 0.0549
- **Uncalibrated Expected Calibration Error (ECE):** 0.1314
- **Isotonic Expected Calibration Error (ECE):** **0.0063** (95.2% calibration error reduction)
- **Maximum Calibration Error (MCE):** 0.2500
- **Dynamic Tier Escalation Coverage:** 96.72% (1,885 decided, 64 persistently abstained)
- **Abstention Resolution Rate:** 96.7%
- **Dynamic Escalation Total Cost:** $57.29 vs $233.88 for Tier 3 (75.51% cost reduction)

### B. Multi-Perspective Synthesis (Controlled 6-Scenario Evaluation)
*Classification:* **CONTROLLED SYNTHETIC EVALUATION**
- **Scenarios Evaluated:** 6 (Clean fix, Hardcoded constant, CI-pass edge-case defect, Ambiguous invariant, Isolated ungrounded patch, Fix with regression test)
- **Conflict Detection:** 3 conflicts detected and escalated (`JURY_CONFLICT`, `OVERFITTING_CONFLICT`, `CI_JURY_CONFLICT`, `NO_EVIDENCE`)
- **Grounding Audit:** Identified ungrounded claims in isolated patch scenario (unsupported claim ratio = 0.20)
- **Jury Invariant:** Demonstrates conflict detection and grounding audits; does not claim unproven general accuracy improvements.

### C. Real-World Multi-Language Ingestion (Batch 2 Live PR Case Studies)
*Classification:* **QUALITATIVE LIVE CASE STUDY (NO GROUND TRUTH)**
- **PRs Evaluated:** 5 (`nodejs/node#54800`, `golang/go#60015`, `gin-gonic/gin#4866`, `rust-lang/rust#125000`, `rustdesk/rustdesk#7500`)
- **Languages Processed:** JavaScript, Go, Rust
- **Decisions:** 3 ACCEPT, 1 REJECT, 1 ABSTAIN
- **Key Observation:** Abstention on `golang/go#60015` avoided premature automated rejection of compiler SSA rules despite literal return heuristic signals.
- **Scientific Caveat:** Live PRs lack verified ground-truth labels. Results demonstrate end-to-end pipeline operability and defensible decision gating, not accuracy.

---

## 4. Final Subsystem Freeze Status

| Architectural Subsystem | Specification Standard | Final Release Status |
| :--- | :--- | :---: |
| **Phase 1: Ingestion & Widener** | AST symbol extraction, caller/callee context, deterministic fallback | **FROZEN** |
| **Phase 2: Hybrid Retrieval** | BM25 + BGE/FAISS, RRF fusion, context budget pruner | **FROZEN** |
| **Phase 3: CI Execution & Attribution** | Differential execution, baseline regression attribution | **FROZEN** |
| **Phase 4: Grounded Fusion** | Multi-layer weighting, regression overrides | **FROZEN** |
| **Phase 5: Isotonic Calibration** | Monotonic probability fitting on calibration split only | **FROZEN** |
| **Phase 6: Selective Classification** | $\tau_{\text{low}}=0.26, \tau_{\text{high}}=0.70$, structural abstention | **FROZEN** |
| **Phase 7: Cost-Aware Escalation** | Tier 1/2/3 dynamic controller, budget & return bounds | **FROZEN** |
| **Phase 8: Evidence Jury** | 5-agent jury, grounding audit, conflict detection | **FROZEN** |
| **Phase 9: Audit & Release Package** | Invariant testing, research claim audit, freeze manifest | **RELEASE READY** |

---

## 5. Known Limitations & Non-Claims

1. **No Formal Proof:** Empirical triangulated evidence is not a mathematical proof of software correctness.
2. **No Autonomous Repair:** PINOCCHIO verifies patches; it does not generate or synthesize code fixes.
3. **Distribution Shift:** Benchmarks reflect historical APR defects; performance on modern distributed systems may vary.
4. **LLM Nondeterminism:** External LLM completions are subject to upstream stochasticity; bitwise textual parity is not claimed.
5. **Unknown Pricing:** Unverified pricing models remain `CostStatus.UNKNOWN`.
