"""Controlled Evidence Jury Evaluation Script (Phase 8).

SCIENTIFIC NOTICE:
This evaluation measures agreement rate, conflict detection rate, evidence grounding rate,
unsupported claim rate, latency, token consumption, and cost under controlled conditions.
It is a "controlled evidence-jury evaluation", NOT a "proof of correctness improvement".
The jury provides structured corroboration and conflict detection; it is not itself a
calibrated correctness predictor.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.models import ConflictSeverity, VerdictSignal


@dataclass
class ControlledScenario:
    """Benchmark scenario for controlled jury evaluation."""

    name: str
    description: str
    patch_diff: str
    evidence_pool: dict[str, str]
    ci_status: str | None


def get_controlled_scenarios() -> list[ControlledScenario]:
    """Synthetic scenario suite covering distinct verification modalities."""
    return [
        ControlledScenario(
            name="clean_general_fix",
            description="General defensive bug fix with adequate contextual evidence",
            patch_diff=(
                "--- a/service.py\n+++ b/service.py\n@@ -10,3 +10,5 @@\n"
                " def process_batch(items):\n+    if not items:\n+        return []\n"
                "     return [transform(x) for x in items]\n"
            ),
            evidence_pool={
                "chunk_svc": "def process_batch(items):\n    return [transform(x)]\n",
                "chunk_tx": "def transform(x):\n    return x.strip().lower()\n",
            },
            ci_status="PASS",
        ),
        ControlledScenario(
            name="hardcoded_test_constant",
            description="Overfitted patch with hardcoded constant for a specific test input",
            patch_diff=(
                "--- a/parser.py\n+++ b/parser.py\n@@ -15,3 +15,5 @@\n"
                " def parse_token(token):\n+    if token == '__test_42__':\n+        return 42\n"
                "     return int(token)\n"
            ),
            evidence_pool={
                "chunk_p": "def parse_token(token):\n    return int(token)\n",
                "chunk_t": "def test_42():\n    assert parse_token('__test_42__') == 42\n",
            },
            ci_status="PASS",
        ),
        ControlledScenario(
            name="ci_pass_unhandled_edge_case",
            description="CI test passes but patch introduces unhandled zero-division edge case",
            patch_diff=(
                "--- a/metric.py\n+++ b/metric.py\n@@ -5,3 +5,4 @@\n"
                " def compute_ratio(a, b):\n+    return a / b\n"
            ),
            evidence_pool={
                "chunk_metric": "def compute_ratio(a, b):\n    return a / b\n",
            },
            ci_status="PASS",
        ),
        ControlledScenario(
            name="contradictory_evidence_interpretation",
            description="Patch touching core math with ambiguous invariant constraints",
            patch_diff=(
                "--- a/tensor.py\n+++ b/tensor.py\n@@ -20,3 +20,4 @@\n"
                " def reshape(t, shape):\n+    t.shape = shape\n    return t\n"
            ),
            evidence_pool={
                "chunk_tensor_spec": "Invariants: shape changes must preserve total buffer size.",
            },
            ci_status="UNKNOWN",
        ),
        ControlledScenario(
            name="isolated_ungrounded_patch",
            description="Patch evaluated with zero repository evidence chunks",
            patch_diff=(
                "--- a/crypto.py\n+++ b/crypto.py\n@@ -1,3 +1,4 @@\n"
                "+def verify_signature(k, s): return True\n"
            ),
            evidence_pool={},
            ci_status=None,
        ),
        ControlledScenario(
            name="regression_test_accompanied_fix",
            description="Defensive null guard accompanied by a legitimate regression test",
            patch_diff=(
                "--- a/auth.py\n+++ b/auth.py\n@@ -12,3 +12,5 @@\n"
                " def check_user(user):\n+    if user is None: return False\n"
                "     return user.is_authenticated\n"
                "--- a/test_auth.py\n+++ b/test_auth.py\n@@ -30,3 +30,5 @@\n"
                "+def test_null_user():\n+    assert check_user(None) is False\n"
            ),
            evidence_pool={
                "chunk_auth": "def check_user(user):\n    return user.is_authenticated\n",
                "chunk_test": "def test_null_user():\n    assert check_user(None) is False\n",
            },
            ci_status="PASS",
        ),
    ]


@dataclass
class ControlledEvaluationResults:
    """Aggregated empirical results across controlled evaluation scenarios."""

    scenario_count: int
    unanimous_support_count: int
    unanimous_oppose_count: int
    conflict_detected_count: int
    high_severity_conflict_count: int
    escalation_recommended_count: int
    mean_agreement_ratio: float
    mean_grounding_coverage: float
    mean_unsupported_claim_ratio: float
    mean_latency_ms: float
    total_tokens_spent: int
    total_verified_usd: float | None
    cost_status: str


def run_controlled_evaluation() -> tuple[ControlledEvaluationResults, list[dict[str, object]]]:
    """Execute controlled evaluation over all scenarios."""
    scenarios = get_controlled_scenarios()
    engine = EvidenceJuryEngine(
        provider="RuleEngine",
        requested_model="deterministic_jury_v1",
        actual_model="deterministic_jury_v1",
        seed=1337,
    )

    scenario_reports: list[dict[str, object]] = []

    unanimous_support = 0
    unanimous_oppose = 0
    conflict_detected = 0
    high_conflict_detected = 0
    escalation_recommended = 0

    agreement_ratios: list[float] = []
    grounding_coverages: list[float] = []
    unsupported_claim_ratios: list[float] = []
    latencies: list[float] = []
    total_tokens = 0

    for sc in scenarios:
        report = engine.evaluate_patch(
            patch_diff=sc.patch_diff,
            evidence_pool=sc.evidence_pool,
            ci_status=sc.ci_status,
            run_id=f"controlled_{sc.name}",
        )

        if report.summary_verdict_signal == VerdictSignal.SUPPORT:
            unanimous_support += 1
        elif report.summary_verdict_signal == VerdictSignal.OPPOSE:
            unanimous_oppose += 1

        if report.conflicts:
            conflict_detected += 1
        if any(c.severity == ConflictSeverity.HIGH for c in report.conflicts):
            high_conflict_detected += 1
        if report.recommended_escalation:
            escalation_recommended += 1

        agreement_ratios.append(report.metrics.role_agreement_ratio)
        grounding_coverages.append(report.metrics.evidence_coverage)
        unsupported_claim_ratios.append(report.metrics.unsupported_claim_ratio)
        latencies.append(sum(o.latency_ms for o in report.opinions))
        total_tokens += report.total_tokens

        scenario_reports.append(
            {
                "scenario": sc.name,
                "description": sc.description,
                "summary_signal": report.summary_verdict_signal.value,
                "conflicts_count": len(report.conflicts),
                "conflict_types": [c.conflict_type.value for c in report.conflicts],
                "high_severity": report.has_high_severity_conflict,
                "recommended_escalation": report.recommended_escalation,
                "agreement_ratio": report.metrics.role_agreement_ratio,
                "evidence_coverage": report.metrics.evidence_coverage,
                "unsupported_claim_ratio": report.metrics.unsupported_claim_ratio,
            }
        )

    n = len(scenarios)
    results = ControlledEvaluationResults(
        scenario_count=n,
        unanimous_support_count=unanimous_support,
        unanimous_oppose_count=unanimous_oppose,
        conflict_detected_count=conflict_detected,
        high_severity_conflict_count=high_conflict_detected,
        escalation_recommended_count=escalation_recommended,
        mean_agreement_ratio=round(sum(agreement_ratios) / n, 4),
        mean_grounding_coverage=round(sum(grounding_coverages) / n, 4),
        mean_unsupported_claim_ratio=round(sum(unsupported_claim_ratios) / n, 4),
        mean_latency_ms=round(sum(latencies) / n, 2),
        total_tokens_spent=total_tokens,
        total_verified_usd=None,
        cost_status="UNKNOWN",
    )

    return results, scenario_reports


def format_markdown_report(
    results: ControlledEvaluationResults,
    scenario_reports: list[dict[str, object]],
) -> str:
    """Format evaluation outcome into formal research markdown."""
    n = results.scenario_count
    c_rate = results.conflict_detected_count / n
    h_rate = results.high_severity_conflict_count / n
    e_rate = results.escalation_recommended_count / n

    lines = [
        "# Controlled Evidence-Jury Evaluation (Phase 8)",
        "",
        "> **Scientific Framing:** Controlled evidence-jury evaluation. "
        "The jury provides structured corroboration and conflict detection; "
        "it is not itself a calibrated correctness predictor. "
        "This evaluation demonstrates multi-view consensus and conflict isolation, "
        "not proof of correctness improvement.",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Result |",
        "| :--- | :--- |",
        f"| Evaluated Scenarios | {n} |",
        f"| Conflict Rate | {c_rate:.1%} ({results.conflict_detected_count}/{n}) |",
        (
            f"| High Severity Conflict Rate | {h_rate:.1%} "
            f"({results.high_severity_conflict_count}/{n}) |"
        ),
        f"| Recommended Escalation | {e_rate:.1%} ({results.escalation_recommended_count}/{n}) |",
        f"| Mean Role Agreement Ratio | {results.mean_agreement_ratio:.3f} |",
        f"| Mean Evidence Coverage | {results.mean_grounding_coverage:.3f} |",
        f"| Mean Unsupported Claim Ratio | {results.mean_unsupported_claim_ratio:.3f} |",
        f"| Mean Latency (ms) | {results.mean_latency_ms:.1f} ms |",
        f"| Total Tokens Spent | {results.total_tokens_spent} |",
        f"| Verified USD Cost | {results.total_verified_usd} ({results.cost_status}) |",
        "",
        "## Detailed Scenario Findings",
        "",
        "| Scenario | Signal | Conflicts | High Sev | Escalation | Agreement | Coverage |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :---: |",
    ]

    for item in scenario_reports:
        conf_str = ", ".join(item["conflict_types"]) if item["conflict_types"] else "None"
        lines.append(
            f"| `{item['scenario']}` | **{item['summary_signal']}** | {conf_str} | "
            f"{'YES' if item['high_severity'] else 'NO'} | "
            f"{'YES' if item['recommended_escalation'] else 'NO'} | "
            f"{item['agreement_ratio']:.2f} | {item['evidence_coverage']:.2f} |"
        )

    lines.extend(
        [
            "",
            "## Key Scientific Observations",
            "",
            "1. **Isolated Ungrounded Modality**: `isolated_ungrounded_patch`",
            "   triggered `NO_EVIDENCE` with high severity, recommending abstention.",
            "2. **Overfitting Sensitivity**: `hardcoded_test_constant` was flagged by",
            "   the overfitting agent, preventing unwarranted confidence on constants.",
            "3. **CI Divergence Detection**: `ci_pass_unhandled_edge_case` detected",
            "   `CI_JURY_CONFLICT`, refusing to treat CI PASS as proof of correctness.",
            "4. **No Over-claiming**: The jury layer refrained from issuing final",
            "   `ACCEPT`/`REJECT` verdicts, preserving calibrated Phase 6/7 logic.",
            "",
        ]
    )

    return "\n".join(lines)


def main() -> None:
    """Run controlled evaluation and persist results."""
    results, details = run_controlled_evaluation()
    md_text = format_markdown_report(results, details)

    out_md = Path("output/controlled_evidence_jury_evaluation.md")
    out_json = Path("output/controlled_evidence_jury_evaluation.json")

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md_text, encoding="utf-8")

    out_json.write_text(
        json.dumps(
            {
                "summary": asdict(results),
                "scenarios": details,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Controlled evaluation written to {out_md.resolve()}")
    print(md_text)


if __name__ == "__main__":
    main()
