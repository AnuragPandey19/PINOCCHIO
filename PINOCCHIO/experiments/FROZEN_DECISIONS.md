# Frozen before the test run - 5 Dec 2026

Everything below was decided on the DEV sample only (20 patches, seed 1042,
disjoint from the test sample). Nothing may change after the test run starts;
if anything does, the test run is void and must be redone under a new name.

| What | Frozen value |
| --- | --- |
| Data | Multi_Benchmarks.zip, data version `d2` (Defects4J developer diffs flipped to buggy->fixed; removed lines before added lines) |
| Main sample | `--apr-only`: repair-tool patches on both sides, 150 size-matched pairs, seed 42 (all Defects4J) |
| Leakage on that sample | format-only lookup 51.7% vs 50% baseline; size-only 50.7% |
| Model | qwen/qwen3-14b, thinking off (`/no_think`), LM Studio |
| Prompt | `patch-only-v2` (benchmark/runner.py PATCH_ONLY_SYSTEM) |
| Decision rules | `rules-v1-2026-12-05` (benchmark/rules.py): rule A main, rule B secondary, web pipeline kept for the record |

## Why the rules changed (dev evidence)

The web pipeline counts the rule-based EVIDENCE_GROUNDING juror, which with no
repository evidence always answers OPPOSE 0.8. On dev that produced 17/20 REJECT
and rejected 8 of 9 decided correct patches. Rules A and B use the 4 model
jurors only and cut at 0 (not tuned).

Dev results (20 patches - a prompt/rule check, not a finding):

| | Rule A | Rule B | Pipeline |
| --- | --- | --- | --- |
| Coverage | 11/20 | 20/20 | 18/20 |
| Selective accuracy | 8/11 | 15/20 | 10/18 |
| False accepts | 1/3 | 1/10 | 0/9 |
| False rejects | 2/8 | 4/10 | 8/9 |

AUC of the model score 0.695. All 4 model jurors UNCERTAIN on 9 patches (2 correct, 7 overfitting).

## Results that must NOT be cited

* Dev AUC 0.93 (run `e1_..._patch-only-v2_s42_dev10p`): measured on backwards
  Defects4J patches and on human-vs-tool pairs.
* Anything from v2.4's simulated Tier 2/3 (see archive/simulated_v2_4/).

## Run settings added 5 Dec 2026, 20:10 - before any test patch was judged successfully

The first test start (19:20) judged nothing: 2 patches ended in errors after ~15
minutes each ("Context size has been exceeded"). LM Studio's log showed up to 4
copies of a request running side by side (the client re-sent after gateway errors,
every ~5 min) and answers running past 1,000-2,800 tokens. On the 20 dev patches
every answer was 265-387 tokens at ~4.7 tokens/s. Changes, none of which can alter
a normal answer:

* the client no longer re-sends a request after a 5xx (llm/custom.py);
* `PINOCCHIO_LLM_MAX_TOKENS=1024` for the test run - 2.6x the longest dev answer, so
  only a runaway answer is cut; a cut answer is recorded as an ERROR, never judged;
* the run talks to LM Studio on the same laptop directly (`http://localhost:<port>/v1`)
  instead of through ngrok;
* errored patches are retried on the next run; the error lines stay in results.jsonl.
