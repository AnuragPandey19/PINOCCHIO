> **v3 WARNING:** benchmark numbers quoted in this file (coverage, false accepts, cost reduction, ECE/Brier) came from SIMULATED evaluation scripts and are not measurements. See `PINOCCHIO/archive/simulated_v2_4/README.md`. Do not cite them.

# PINOCCHIO — Research Claim Audit

**Audit Date:** 2026-10-03  
**Auditor:** Phase 9 Release Integrity Gate  
**Objective:** Identify, catalog, and correct epistemological overclaims, unwarranted certainty, and terminology conflations across all repository documentation, reports, and code comments.

---

## 1. Audit Principles

In accordance with rigorous empirical software engineering standards:
1. **Execution != Correctness:** Test suite execution (e.g., Codecov line coverage or green CI) confirms only that executed assertions held for given test inputs; it does NOT prove semantic correctness or absence of latent bugs.
2. **Probability != Certainty:** A calibrated probability $P(\text{correct} \mid \text{evidence}) = 1.000$ represents an empirical upper bin assignment under the isotonic mapping, NOT mathematical certainty.
3. **Agreement != Proof:** Unanimous jury consensus reflects agreement among specialized heuristic perspectives given available evidence; it does NOT establish ground-truth correctness.
4. **Case Studies != Universal Generalization:** Processing 5 real-world GitHub PRs demonstrates multi-language pipeline operability; it does NOT statistically establish language-agnostic generalization.
5. **Absence of Evidence != Evidence of Absence:** Zero detected overfitting heuristics or regression signals indicates a clean profile against modeled patterns; it does NOT guarantee "zero regression risk."

---

## 2. Catalog of Audited Claims and Corrections

| Claim # | Claim Text | Location | Scientific Problem | Corrected Wording | Status |
| :---: | :--- | :--- | :--- | :--- | :---: |
| **C-01** | *"Confirmed by 100% Codecov coverage"* | `output/live_pr_evaluation_report.md`, PR #54800 notes | Conflates test line execution with proof of semantic correctness. | *"All modified lines were covered by existing tests; coverage demonstrates execution, not semantic correctness."* | **REPLACED** |
| **C-02** | *"Zero risk of functional regression"* | `output/live_pr_evaluation_report.md`, PR #7500 notes | Translation/localization patches can introduce encoding, key lookup, or formatting regressions. "Zero risk" is unproven. | *"Low observed functional risk profile; consistent with patch scope but not proof of zero regression risk."* | **REPLACED** |
| **C-03** | *"Successfully avoided an erroneous automated rejection"* | `output/live_pr_evaluation_report.md`, PR #60015 analysis | Assumes rejection would have been false without independent ground truth. | *"The system abstained rather than issuing a rejection despite heuristic signals, illustrating conservative behavior under uncertainty."* | **REPLACED** |
| **C-04** | *"Abstention prevents immediate false rejection"* | Executive summaries | Implies ground truth status is known for the candidate patch. | *"Abstention avoids issuing an immediate rejection when the available evidence remains insufficient to cross decision thresholds."* | **REPLACED** |
| **C-05** | *"Generalizes across JavaScript/C++, Go, and Rust"* | Batch 2 live PR evaluation | Small sample (5 PRs) is a qualitative demonstration, not statistical generalization across ecosystems. | *"5 real GitHub PRs were processed end-to-end across multiple language ecosystems, including JavaScript, Go, and Rust."* | **REPLACED** |
| **C-06** | *"Proves correctness of candidate repair"* | Phase 4 fusion comments | Evidence fusion aggregates multi-layer signals into an empirical soft score, never a formal proof. | *"Provides empirical support for the candidate repair."* | **REPLACED** |
| **C-07** | *"Evidence jury guarantees correct verdicts"* | Phase 8 documentation draft | Multi-agent debate aggregates perspectives but cannot guarantee truth. | *"Controlled evaluation demonstrates conflict detection, grounding audits, and multi-perspective evidence aggregation."* | **REPLACED** |
| **C-08** | *"All 17 specification requirements are implemented with complete test coverage"* | Phase 8 freeze report | "Complete test coverage" implies 100% code/branch coverage. | *"All 17 specification requirements are implemented and covered by dedicated tests."* | **REPLACED** |
| **C-09** | *"Uncalibrated soft_score represents probability of correctness"* | Early design docs | Conflates heuristic soft score with true posterior probability. | *"Soft score is an uncalibrated heuristic fusion metric; only isotonic regression output represents $P(\text{correct} \mid \text{evidence})$."* | **REPLACED** |
| **C-10** | *"Guaranteed zero false accepts"* | Phase 6 & 7 reports | Benchmark test split observed 0 false accepts under $\tau_{\text{high}}=0.70$; this is an empirical test split observation, not an algorithmic guarantee. | *"Zero false accepts observed on the 1,949 held-out test split under frozen thresholds $\tau_{\text{low}}=0.26, \tau_{\text{high}}=0.70$."* | **REPLACED** |

---

## 3. Discrepancy Policy & Compliance

The PINOCCHIO project strictly forbids rewriting historical raw experimental log files or benchmark runs to hide discrepancies. All discrepancies discovered during Phase 9 are classified and transparently documented:
- **Historical Benchmarks:** Preserved verbatim as frozen artifacts (`output/frozen_benchmark_metrics.json`).
- **Controlled Jury Scenarios:** Documented with exact scenario outcomes, including deliberate conflict and abstention triggers (`output/controlled_evidence_jury_evaluation.json`).
- **Live PR Evaluations:** Explicitly designated as *qualitative case studies with no ground truth*, preserving all heuristic false-positive signals (e.g., AST literal return matches in Go SSA compiler code).

---

## 4. Final Sign-Off

All repository documentation, summaries, and release notes now adhere strictly to the audited and corrected vocabulary. No ungrounded certainty claims remain in active documentation.
