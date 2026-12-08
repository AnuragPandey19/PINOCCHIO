# Results: e1_qwen-qwen3-14b_patch-only-v2_d2_apr_s42_150p  [TEST]

Patches judged: 300 (300 ok, 0 errors). Labels: {'correct': 150, 'overfitting': 150}. Models: qwen/qwen3-14b.
Lines in results.jsonl: 302 (2 earlier error lines replaced by a retry).
Decision rules: rules-v1-2026-12-05 (benchmark/rules.py), fixed before the test run. Rule A is the main result.

| Measure | Rule A (main) | Rule B (secondary) | Web pipeline |
| --- | --- | --- | --- |
| Verdicts | {"ACCEPT": 81, "ABSTAIN": 150, "REJECT": 69} | {"ACCEPT": 81, "REJECT": 219} | {"REJECT": 254, "ACCEPT": 17, "ABSTAIN": 29} |
| Coverage (decided / judged) | 50.0% (150/300; 95% CI 44.4%-55.6%) | 100.0% (300/300; 95% CI 98.7%-100.0%) | 90.3% (271/300; 95% CI 86.5%-93.2%) |
| Selective accuracy | 68.0% (102/150; 95% CI 60.2%-74.9%) | 64.3% (193/300; 95% CI 58.8%-69.5%) | 57.2% (155/271; 95% CI 51.2%-62.9%) |
| False-accept rate (overfitting accepted) | 32.2% (19/59; 95% CI 21.7%-44.9%) | 12.7% (19/150; 95% CI 8.3%-18.9%) | 2.1% (3/144; 95% CI 0.7%-5.9%) |
| False-reject rate (correct rejected) | 31.9% (29/91; 95% CI 23.2%-42.0%) | 58.7% (88/150; 95% CI 50.7%-66.2%) | 89.0% (113/127; 95% CI 82.3%-93.3%) |

| Rule-free measure | Value |
| --- | --- |
| AUC, model confidence score | 0.6411 |
| AUC, support share (pipeline score) | 0.6658 |
| All 4 model jurors UNCERTAIN (correct / overfitting) | 59 / 91 |
| Baseline: always REJECT, accuracy | 0.5 |
| Baseline: Tier 1 detector, AUC | 0.4937 |
| Median seconds per patch | 72.5 |
| Tokens (all calls) / of which thinking | 367388 / 0 |

## By benchmark (rule A)

| Benchmark | Judged | Coverage | Selective accuracy | False-accept | AUC |
| --- | --- | --- | --- | --- | --- |
| Defects4j | 300 | 50.0% (150/300; 95% CI 44.4%-55.6%) | 68.0% (102/150; 95% CI 60.2%-74.9%) | 32.2% (19/59; 95% CI 21.7%-44.9%) | 0.6411 |

Patch text only (normalised); no bug report, no repository context, CI UNKNOWN. Rules A and B use the 4 model jurors only; the pipeline column also counts the rule-based grounding juror, which always opposes when there is no repository evidence.
