# Quarantined: simulated evaluation from v2.4 (do not cite)

Everything in this folder was moved out of the live system in v3 (4 Dec 2026).

**Why.** These scripts do not measure the system. For Tier 2 (CI) and Tier 3
(LLM audit) they read each patch's true label and generate a score that agrees
with it, plus random noise; cost and latency are random numbers. Example,
`scripts/run_frozen_benchmark_evaluation.py`:

```python
elif true_label == 1:
    new_soft = 0.90 + noise          # patch is known correct -> high score
...
usd = rng_sim.uniform(0.020, 0.035)  # "cost" is a random number
```

So the reports in `output/` (96.7% coverage, 0 false accepts, 75% cost reduction,
ECE 0.0063, ...) are generated, not measured, and must not appear in any paper,
report, slide or viva answer.

**What is real.** Rerun honestly on all 7,794 patches, Tier 1 (the static
overfitting detector) scores AUC 0.486 - no better than chance - and a calibrator
fitted on its real scores predicts the base rate (0.337) for every patch.

Kept, not deleted, so the history is traceable.

| Moved here | What it did |
| --- | --- |
| scripts/run_frozen_benchmark_evaluation.py | label-derived Tier 2/3 scores, random cost/latency |
| scripts/run_repository_disjoint_evaluation.py | same pattern |
| scripts/run_defects4j_evaluation.py | same pattern |
| scripts/run_live_pr_evaluation.py | calibrator fitted on label-derived scores |
| scripts/run_tier2_escalation_experiment.py | same calibration pattern |
| scripts/run_random_github_evaluation.py | wraps run_live_pr_evaluation.py |
| scripts/verify_frozen_benchmark_results.py, build_reproducibility_package.py | package/verify the outputs above |
| tests/test_random_github_selection.py | tested the wrapper above |
| output/* | the reports and metrics those scripts produced |
