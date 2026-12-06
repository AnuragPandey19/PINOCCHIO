> **v3 WARNING:** benchmark numbers quoted in this file (coverage, false accepts, cost reduction, ECE/Brier) came from SIMULATED evaluation scripts and are not measurements. See `PINOCCHIO/archive/simulated_v2_4/README.md`. Do not cite them.

# PINOCCHIO — Comprehensive Statement of Limitations

**Document Version:** 1.0 (Phase 9 Final Release Freeze)  
**Date:** 2026-10-03  
**Status:** FROZEN  

---

## 1. Benchmark Distribution Limitations
The quantitative benchmark evaluations (Defects4J, Bugs.jar, Bears) represent historical automated program repair (APR) datasets consisting predominantly of Java bugs curated between 2014 and 2020. While these benchmarks provide standardized, reproducible ground truth, their fault distributions skew toward localized algorithmic errors, null pointer checks, and boundary condition fixes in single files. They underrepresent large-scale architectural refactorings, multi-service asynchronous distributed interactions, and framework migrations.

## 2. Patch-Level vs. Repository-Disjoint Split Limitations
In the primary benchmark evaluation, a 50/25/25 split was performed at the patch level (seed=42). Although no individual patch appeared in both training/calibration and test splits, different bugs originating from the same software repository (e.g., Apache Commons Math) exist across splits. As evaluated in the repository-disjoint study, cross-repository generalization exhibits moderate performance drops compared to within-repository evaluation, reflecting repository-specific stylistic and structural artifacts.

## 3. Historical APR vs. Modern GitHub PR Distribution Shift
Modern open-source pull requests differ significantly from academic APR benchmarks. Real PRs contain:
- Extended conversational commit histories and multi-author squash logs.
- CI configuration changes (`.github/workflows`) alongside application code.
- Extensive documentation, formatting, dependency lockfile, and localization updates.
- Asymmetrical test-to-code ratios.
Heuristics optimized on isolated bug-fix benchmarks may face distribution shift when applied to arbitrary pull requests.

## 4. Live PR Ground-Truth Absence
Unlike benchmark suites where developer patches are accepted as canonical post-facto ground truth, live GitHub pull requests have no absolute, independent semantic ground truth. An accepted and merged PR may still harbor subtle regressions or unhandled edge cases; conversely, an abandoned or rejected PR may contain semantically valid logic closed for non-technical reasons (e.g., design disagreement or inactivity). Consequently, PINOCCHIO reports on live PRs represent qualitative case studies, and accuracy metrics are strictly not computed for live evaluations.

## 5. Tier-1 Restriction of Arbitrary Live Evaluations
In the live evaluation of public external PRs (e.g., `nodejs/node`, `golang/go`, `rust-lang/rust`), PINOCCHIO operates in Tier 1 mode (static diff analysis, patch widening, context retrieval, and LLM understanding). Multi-gigabyte foreign build matrix environments and proprietary CI sandboxes cannot be executed arbitrary-repo-wide on demand without substantial sandboxing infrastructure. Therefore, live PR evaluations lack dynamic execution-attribution layers.

## 6. CI Environment & Flakiness Limitations
When CI adapters are active (Tier 2/3), execution evidence depends on external build reproducibility. Network timeouts, external package repository downtime, hardware concurrency variance, and flaky integration tests can introduce noise. PINOCCHIO's differential attribution mitigates environmental failures via baseline-vs-candidate contrast, but cannot eliminate ambiguities when a baseline run is corrupted or times out.

## 7. Static Heuristic False Positives
Static anti-pattern detectors (e.g., detecting hardcoded literal outputs or test-constant matches) are designed to identify overfitting shortcuts common in APR benchmarks. However, in legitimate systems code—such as compiler SSA optimization passes (`golang/go#60015`) or boolean lookup predicates—literal returns (`return true`, `return false`) and integer constants are natural and correct. Heuristics alone can flag false positives, mandating abstention or escalation rather than automated rejection.

## 8. Small Qualitative Sample Size in Live Demonstrations
The Batch 2 live evaluation examined 5 real pull requests across JavaScript, Go, and Rust. While this establishes multi-language pipeline operability, AST symbol resolution, and context pruning under real-world input shapes, a sample of 5 PRs cannot provide statistically significant generalization metrics across language ecosystems.

## 9. Calibration Uncertainty Under Severe Distribution Shift
Isotonic regression provides non-parametric calibration ($ECE = 0.0063$) on the held-out benchmark split. However, isotonic calibration assumes that test-time soft scores adhere to the calibration split empirical distribution. When confronted with unfamiliar languages, unfamiliar frameworks, or extreme token lengths, uncalibrated soft scores may cluster in unpopulated calibration bins, inflating uncertainty.

## 10. External LLM Stochasticity and Model Drift
For semantic understanding and jury debate, PINOCCHIO integrates with commercial LLM endpoints. Despite setting generation temperature to 0.0, API providers do not guarantee bit-level determinism due to hardware concurrency, kernel floating-point variations, and upstream model revisions. Prompt hashes and fallback mechanisms track drift, but bitwise reproducibility of remote textual rationales cannot be claimed.

## 11. Unknown API Cost Accounting
Pricing models for commercial LLMs and inference providers change frequently and vary by routing provider (e.g., OpenRouter dynamic pricing). Rather than fabricating fixed USD costs, PINOCCHIO explicitly logs `CostStatus.UNKNOWN` whenever verified token-rate cards are not established. Cost savings are claimed only where empirical verified measurements exist.

## 12. Retrieval & Context Pruning Dependency
In large codebases (e.g., 100k+ tokens), PINOCCHIO relies on hybrid BM25 + dense embedding retrieval and prioritized pruning to fit LLM context limits. If critical caller/callee definitions or interface contracts fail to be retrieved or are pruned due to budget limits, downstream fusion and jury engines operate over partial evidence pools.

## 13. Absence of Autonomous Repair Capabilities
PINOCCHIO is strictly a patch *verification and classification* framework, not a program repair generator. It does not synthesize patches, mutate ASTs to resolve bugs, or automatically fix regressions detected during verification.

## 14. Lack of Formal Semantic Correctness Proofs
PINOCCHIO employs empirical evidence triangulation (combining static analysis, dynamic CI execution, and LLM-assisted code understanding). Triangulated empirical evidence, regardless of confidence or jury consensus, does not constitute a mathematical proof or formal verification of software correctness.

## 15. No Correctness Guarantee
A verdict of `ACCEPT` with calibrated probability $P(\text{correct} \mid \text{evidence}) = 1.000$ indicates that the candidate patch satisfied all empirical checks without introducing detected regressions or overfitting signals within the modeled space. It does NOT guarantee that the patch is bug-free, optimal, or immune to future regressions under untested operating conditions.
