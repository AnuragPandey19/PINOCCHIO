# Results: e1_qwen-qwen3-14b_patch-only-v2_s42_dev10p

Patches judged: 20 (20 ok, 0 errors). Labels: {'correct': 10, 'overfitting': 10}. Models: qwen/qwen3-14b.

| Measure | Value |
| --- | --- |
| Coverage (decided / judged) | 85.0% (17/20; 95% CI 64.0%-94.8%) |
| Selective accuracy | 70.6% (12/17; 95% CI 46.9%-86.7%) |
| False-accept rate (overfitting accepted) | 0.0% (0/10; 95% CI -0.0%-27.8%) |
| False-reject rate (correct rejected) | 71.4% (5/7; 95% CI 35.9%-91.8%) |
| AUC, model confidence score | 0.93 |
| AUC, support share (pipeline score) | 0.925 |
| Baseline: always REJECT, accuracy | 0.5 |
| Baseline: Tier 1 detector, AUC | 0.55 |
| Median seconds per patch | 52.41 |
| Tokens (all calls) / of which thinking | 28650 / 0 |

## By benchmark

| Benchmark | Judged | Coverage | Selective accuracy | False-accept | AUC |
| --- | --- | --- | --- | --- | --- |
| Bears | 4 | 100.0% (4/4; 95% CI 51.0%-100.0%) | 75.0% (3/4; 95% CI 30.1%-95.4%) | 0.0% (0/2; 95% CI 0.0%-65.8%) | 1.0 |
| Bugsjar | 10 | 90.0% (9/10; 95% CI 59.6%-98.2%) | 66.7% (6/9; 95% CI 35.4%-87.9%) | 0.0% (0/5; 95% CI -0.0%-43.5%) | 0.94 |
| Defects4j | 6 | 66.7% (4/6; 95% CI 30.0%-90.3%) | 75.0% (3/4; 95% CI 30.1%-95.4%) | 0.0% (0/3; 95% CI 0.0%-56.1%) | 0.8889 |

Verdicts: {"REJECT": 15, "ACCEPT": 2, "ABSTAIN": 3}

Patch text only (normalised); no bug report, no repository context, CI UNKNOWN. Thresholds 0.40/0.70 on the support share are the web pipeline's, uncalibrated.
