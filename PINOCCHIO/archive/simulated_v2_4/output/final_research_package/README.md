# PINOCCHIO Final Research & Reproducibility Package

**Package Version:** 1.0 (Phase 9 Release Freeze)  
**Date:** 2026-10-03  
**Git Commit SHA:** `8916eaf92236fbd10f1a779a64f987f341c9e642`  
**License / Policy:** Academic & Research Artifact Freeze  

---

## 1. Package Contents

This directory contains the complete, frozen research bundle for PINOCCHIO:

- `manifest.json`: Full release artifact manifest, file checksums, and evaluation mappings.
- `environment.txt`: Exact runtime environment, Python build, OS, and key dependency versions.
- `git_state.txt`: Git branch, commit SHA, and repository clean state.
- `test_results.txt`: Comprehensive unit, integration, and audit test pass summary.
- `benchmark_manifest.json`: 7,794-patch multi-benchmark dataset manifest and split definitions.
- `benchmark_metrics.json`: Primary quantitative evaluation metrics across Dev, Calib, and Test splits.
- `calibration_metrics.json`: Reliability bin distributions, Brier score, ECE, and MCE comparison.
- `decision_metrics.json`: Selective classification coverage, risk, accuracy, and abstention breakdown.
- `cost_metrics.json`: Multi-tier escalation cost accounting, latency, and resolution rate benchmarks.
- `jury_evaluation.json`: 6-scenario controlled evidence jury synthesis and conflict detection results.
- `live_pr_results.json`: Batch 2 real-world GitHub PR evaluation results and provenance hashes.
- `reproducibility_report.md`: Formal reproducibility audit report (deterministic vs external-model).
- `research_claim_audit.md`: Audited catalog of scientific terminology and epistemological bounds.
- `limitations.md`: Complete 15-point statement of technical limitations and non-claims.

---

## 2. Invariant Checklist

- [x] Zero held-out test data used for calibrator fitting or threshold tuning.
- [x] Frozen decision thresholds: $\tau_{\text{low}} = 0.26, \tau_{\text{high}} = 0.70$.
- [x] Epistemological separation: $\text{soft\_score} \neq P(\text{correct})$; $\text{ABSTAIN} \neq \text{REJECT}$.
- [x] Unverified API pricing tracked as `CostStatus.UNKNOWN` (no fabricated USD costs).
- [x] No credentials or secrets committed or embedded in artifacts.
- [x] Bit-for-bit deterministic reproducibility verified across all non-LLM algorithmic stages.
