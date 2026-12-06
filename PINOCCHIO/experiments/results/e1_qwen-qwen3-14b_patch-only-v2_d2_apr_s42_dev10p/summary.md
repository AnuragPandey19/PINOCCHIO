# Results: e1_qwen-qwen3-14b_patch-only-v2_d2_apr_s42_dev10p  [DEV]

Patches judged: 20 (20 ok, 0 errors). Labels: {'correct': 10, 'overfitting': 10}. Models: qwen/qwen3-14b.
Decision rules: rules-v1-2026-12-05 (benchmark/rules.py), fixed before the test run. Rule A is the main result.

| Measure | Rule A (main) | Rule B (secondary) | Web pipeline |
| --- | --- | --- | --- |
| Verdicts | {"ACCEPT": 7, "ABSTAIN": 9, "REJECT": 4} | {"ACCEPT": 7, "REJECT": 13} | {"REJECT": 17, "ACCEPT": 1, "ABSTAIN": 2} |
| Coverage (decided / judged) | 55.0% (11/20; 95% CI 34.2%-74.2%) | 100.0% (20/20; 95% CI 83.9%-100.0%) | 90.0% (18/20; 95% CI 69.9%-97.2%) |
| Selective accuracy | 72.7% (8/11; 95% CI 43.4%-90.2%) | 75.0% (15/20; 95% CI 53.1%-88.8%) | 55.6% (10/18; 95% CI 33.7%-75.4%) |
| False-accept rate (overfitting accepted) | 33.3% (1/3; 95% CI 6.2%-79.2%) | 10.0% (1/10; 95% CI 1.8%-40.4%) | 0.0% (0/9; 95% CI 0.0%-29.9%) |
| False-reject rate (correct rejected) | 25.0% (2/8; 95% CI 7.1%-59.1%) | 40.0% (4/10; 95% CI 16.8%-68.7%) | 88.9% (8/9; 95% CI 56.5%-98.0%) |

| Rule-free measure | Value |
| --- | --- |
| AUC, model confidence score | 0.695 |
| AUC, support share (pipeline score) | 0.735 |
| All 4 model jurors UNCERTAIN (correct / overfitting) | 2 / 7 |
| Baseline: always REJECT, accuracy | 0.5 |
| Baseline: Tier 1 detector, AUC | 0.5 |
| Median seconds per patch | 70.48 |
| Tokens (all calls) / of which thinking | 24311 / 0 |

## By benchmark (rule A)

| Benchmark | Judged | Coverage | Selective accuracy | False-accept | AUC |
| --- | --- | --- | --- | --- | --- |
| Defects4j | 20 | 55.0% (11/20; 95% CI 34.2%-74.2%) | 72.7% (8/11; 95% CI 43.4%-90.2%) | 33.3% (1/3; 95% CI 6.2%-79.2%) | 0.695 |

Patch text only (normalised); no bug report, no repository context, CI UNKNOWN. Rules A and B use the 4 model jurors only; the pipeline column also counts the rule-based grounding juror, which always opposes when there is no repository evidence.
