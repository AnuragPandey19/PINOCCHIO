# Controlled Evidence-Jury Evaluation (Phase 8)

> **Scientific Framing:** Controlled evidence-jury evaluation. The jury provides structured corroboration and conflict detection; it is not itself a calibrated correctness predictor. This evaluation demonstrates multi-view consensus and conflict isolation, not proof of correctness improvement.

## Summary Metrics

| Metric | Result |
| :--- | :--- |
| Evaluated Scenarios | 6 |
| Conflict Rate | 50.0% (3/6) |
| High Severity Conflict Rate | 50.0% (3/6) |
| Recommended Escalation | 50.0% (3/6) |
| Mean Role Agreement Ratio | 0.967 |
| Mean Evidence Coverage | 0.833 |
| Mean Unsupported Claim Ratio | 0.033 |
| Mean Latency (ms) | 1.0 ms |
| Total Tokens Spent | 0 |
| Verified USD Cost | None (UNKNOWN) |

## Detailed Scenario Findings

| Scenario | Signal | Conflicts | High Sev | Escalation | Agreement | Coverage |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| `clean_general_fix` | **SUPPORT** | None | NO | NO | 1.00 | 1.00 |
| `hardcoded_test_constant` | **UNCERTAIN** | JURY_CONFLICT, OVERFITTING_CONFLICT | YES | YES | 0.80 | 1.00 |
| `ci_pass_unhandled_edge_case` | **UNCERTAIN** | CI_JURY_CONFLICT | YES | YES | 1.00 | 1.00 |
| `contradictory_evidence_interpretation` | **SUPPORT** | None | NO | NO | 1.00 | 1.00 |
| `isolated_ungrounded_patch` | **UNCERTAIN** | NO_EVIDENCE | YES | YES | 1.00 | 0.00 |
| `regression_test_accompanied_fix` | **SUPPORT** | None | NO | NO | 1.00 | 1.00 |

## Key Scientific Observations

1. **Isolated Ungrounded Modality**: `isolated_ungrounded_patch`
   triggered `NO_EVIDENCE` with high severity, recommending abstention.
2. **Overfitting Sensitivity**: `hardcoded_test_constant` was flagged by
   the overfitting agent, preventing unwarranted confidence on constants.
3. **CI Divergence Detection**: `ci_pass_unhandled_edge_case` detected
   `CI_JURY_CONFLICT`, refusing to treat CI PASS as proof of correctness.
4. **No Over-claiming**: The jury layer refrained from issuing final
   `ACCEPT`/`REJECT` verdicts, preserving calibrated Phase 6/7 logic.
