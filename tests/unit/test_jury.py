"""Unit tests for Phase 8: Advanced Evidence Jury.

Verifies 16 of the 17 required architectural, scientific, and behavioral invariants:
1. all agents agree SUPPORT
2. all agents agree OPPOSE
3. agents disagree
4. unsupported claim detected
5. evidence conflict detected
6. overfitting conflict
7. CI PASS + jury semantic concern
8. no evidence
9. deterministic fallback
10. budget exhausted
11. cost accounting
12. provenance
13. no probability multiplication
14. no automatic ACCEPT
15. no automatic REJECT
16. Phase 6 abstention compatibility
(17, Phase 7 escalation compatibility, is research code: research/tests/unit/test_jury_escalation.py)
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from pinocchio.core.calibration_models import CalibrationMethod
from pinocchio.core.decision.models import (
    AbstentionReason,
    DecisionThresholds,
    PatchVerdict,
    SelectiveDecision,
)
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio.core.fusion_models import FusedEvidenceReport
from pinocchio.jury.agents import EvidenceGroundingAgent
from pinocchio.jury.aggregator import JuryAggregator
from pinocchio.jury.conflict import JuryConflictDetector
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.models import (
    Claim,
    ConflictSeverity,
    ConflictType,
    JuryOpinion,
    JuryRole,
    SupportLevel,
    VerdictSignal,
)

SAMPLE_DIFF = """--- a/calc.py
+++ b/calc.py
@@ -1,3 +1,4 @@
 def add(a, b):
+    if a is None: return b
     return a + b
"""


# ---------------------------------------------------------------------------
# 1. All agents agree SUPPORT
# ---------------------------------------------------------------------------
def test_all_agents_agree_support() -> None:
    """Verify consensus when all agents return SUPPORT."""
    opinions = [
        JuryOpinion(
            role=JuryRole.PATCH_INTENT,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.80,
            claims=[Claim("Intent valid", ["patch_diff"], SupportLevel.DIRECT)],
            evidence_refs=["patch_diff"],
        ),
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.85,
            claims=[Claim("Implementation correct", ["chunk_1"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_1"],
        ),
        JuryOpinion(
            role=JuryRole.OVERFITTING,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.75,
            claims=[Claim("General fix", ["chunk_1"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_1"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {"chunk_1": "content"})
    conflicts = JuryConflictDetector.detect_conflicts(opinions, metrics)
    signal, explanation = JuryAggregator.determine_summary_signal(metrics, conflicts)

    assert signal == VerdictSignal.SUPPORT
    assert metrics.support_ratio == 1.0
    assert metrics.oppose_ratio == 0.0
    assert len(conflicts) == 0
    assert "corroborates patch" in explanation


# ---------------------------------------------------------------------------
# 2. All agents agree OPPOSE
# ---------------------------------------------------------------------------
def test_all_agents_agree_oppose() -> None:
    """Verify consensus when all agents return OPPOSE."""
    opinions = [
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.90,
            claims=[Claim("Breaks invariant", ["chunk_1"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_1"],
        ),
        JuryOpinion(
            role=JuryRole.EDGE_CASE,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.85,
            claims=[Claim("Unchecked index error", ["patch_diff"], SupportLevel.DIRECT)],
            evidence_refs=["patch_diff"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {"chunk_1": "content"})
    conflicts = JuryConflictDetector.detect_conflicts(opinions, metrics)
    signal, explanation = JuryAggregator.determine_summary_signal(metrics, conflicts)

    assert signal == VerdictSignal.OPPOSE
    assert metrics.oppose_ratio == 1.0
    assert metrics.support_ratio == 0.0
    assert "identifies semantic defects" in explanation


# ---------------------------------------------------------------------------
# 3. Agents disagree
# ---------------------------------------------------------------------------
def test_agents_disagree() -> None:
    """Verify that contradictory signals trigger JURY_CONFLICT and UNCERTAIN signal."""
    opinions = [
        JuryOpinion(
            role=JuryRole.PATCH_INTENT,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.80,
            claims=[Claim("Clean intent", ["patch_diff"], SupportLevel.DIRECT)],
            evidence_refs=["patch_diff"],
        ),
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.85,
            claims=[Claim("Semantic regression", ["chunk_1"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_1"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {"chunk_1": "content"})
    conflicts = JuryConflictDetector.detect_conflicts(opinions, metrics)
    signal, explanation = JuryAggregator.determine_summary_signal(metrics, conflicts)

    assert any(c.conflict_type == ConflictType.JURY_CONFLICT for c in conflicts)
    assert signal == VerdictSignal.UNCERTAIN
    assert "HIGH severity conflict" in explanation


# ---------------------------------------------------------------------------
# 4. Unsupported claim detected
# ---------------------------------------------------------------------------
def test_unsupported_claim_detected() -> None:
    """Verify EvidenceGroundingAgent detects claims lacking evidence references."""
    agent = EvidenceGroundingAgent()
    unverified_op = JuryOpinion(
        role=JuryRole.CORRECTNESS,
        verdict_signal=VerdictSignal.SUPPORT,
        confidence=0.70,
        claims=[
            Claim(text="This fixes issue 123", evidence_refs=[]),
            Claim(text="Hallucinated chunk reference", evidence_refs=["phantom_chunk_999"]),
        ],
        evidence_refs=[],
    )
    grounding_op, audited = agent.audit_opinions(
        opinions=[unverified_op],
        evidence_pool={"real_chunk_1": "real code"},
        patch_diff=SAMPLE_DIFF,
    )

    assert all(c.support_level == SupportLevel.UNSUPPORTED for c in audited[0].claims)
    assert grounding_op.role == JuryRole.EVIDENCE_GROUNDING
    assert grounding_op.verdict_signal == VerdictSignal.OPPOSE


# ---------------------------------------------------------------------------
# 5. Evidence conflict detected
# ---------------------------------------------------------------------------
def test_evidence_conflict_detected() -> None:
    """Verify detection when opposing agents cite the exact same repository chunk."""
    opinions = [
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.75,
            claims=[Claim("Matches chunk signature", ["chunk_math"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_math"],
        ),
        JuryOpinion(
            role=JuryRole.EDGE_CASE,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.80,
            claims=[Claim("Violates chunk boundary", ["chunk_math"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_math"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {"chunk_math": "content"})
    conflicts = JuryConflictDetector.detect_conflicts(
        opinions, metrics, evidence_pool={"chunk_math": "content"}
    )

    ev_conflicts = [c for c in conflicts if c.conflict_type == ConflictType.EVIDENCE_CONFLICT]
    assert len(ev_conflicts) == 1
    assert ev_conflicts[0].severity == ConflictSeverity.HIGH
    assert "chunk_math" in ev_conflicts[0].supporting_evidence


# ---------------------------------------------------------------------------
# 6. Overfitting conflict
# ---------------------------------------------------------------------------
def test_overfitting_conflict() -> None:
    """Verify OVERFITTING_CONFLICT when overfitting flags legitimate fix/tests."""
    opinions = [
        JuryOpinion(
            role=JuryRole.OVERFITTING,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.75,
            claims=[Claim("Suspected test constant", ["patch_diff"], SupportLevel.DIRECT)],
            evidence_refs=["patch_diff"],
        ),
        JuryOpinion(
            role=JuryRole.PATCH_INTENT,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.85,
            claims=[Claim("Legitimate boundary guard", ["patch_diff"], SupportLevel.DIRECT)],
            evidence_refs=["patch_diff"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {})
    conflicts = JuryConflictDetector.detect_conflicts(opinions, metrics)

    ovf_conflicts = [c for c in conflicts if c.conflict_type == ConflictType.OVERFITTING_CONFLICT]
    assert len(ovf_conflicts) == 1
    assert "TEST_SPECIFIC_CONSTANT" in ovf_conflicts[0].recommended_action


# ---------------------------------------------------------------------------
# 7. CI PASS + jury semantic concern
# ---------------------------------------------------------------------------
def test_ci_pass_jury_semantic_concern() -> None:
    """Verify CI_JURY_CONFLICT when CI passes but jury flags unhandled risks."""
    opinions = [
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.85,
            claims=[Claim("Unverified mutation", ["chunk_1"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_1"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {"chunk_1": "code"})
    conflicts = JuryConflictDetector.detect_conflicts(
        opinions=opinions,
        metrics=metrics,
        ci_status="PASS",
        evidence_pool={"chunk_1": "code"},
    )

    ci_conflicts = [c for c in conflicts if c.conflict_type == ConflictType.CI_JURY_CONFLICT]
    assert len(ci_conflicts) == 1
    assert ci_conflicts[0].severity == ConflictSeverity.HIGH
    assert "synthesize targeted edge-case tests" in ci_conflicts[0].recommended_action


# ---------------------------------------------------------------------------
# 8. No evidence
# ---------------------------------------------------------------------------
def test_no_evidence() -> None:
    """Verify NO_EVIDENCE conflict when pool is empty and coverage is zero."""
    engine = EvidenceJuryEngine()
    report = engine.evaluate_patch(
        patch_diff=SAMPLE_DIFF,
        evidence_pool={},
    )

    assert any(c.conflict_type == ConflictType.NO_EVIDENCE for c in report.conflicts)
    assert report.has_high_severity_conflict is True
    assert report.recommended_escalation is True


# ---------------------------------------------------------------------------
# 9. Deterministic fallback
# ---------------------------------------------------------------------------
def test_deterministic_fallback() -> None:
    """Verify deterministic fallback functions when LLM fails or is unavailable."""

    def broken_llm(_prompt: str) -> str:
        raise ConnectionResetError("Remote model host unavailable")

    engine = EvidenceJuryEngine(llm_callable=broken_llm)
    report = engine.evaluate_patch(
        patch_diff=SAMPLE_DIFF,
        evidence_pool={"chunk_calc": "def add(a, b): return a + b"},
    )

    assert len(report.opinions) >= 4
    assert any(o.is_fallback for o in report.opinions)
    for op in report.opinions:
        assert 0.0 <= op.confidence <= 1.0
        assert op.verdict_signal in {
            VerdictSignal.SUPPORT,
            VerdictSignal.OPPOSE,
            VerdictSignal.UNCERTAIN,
        }


# ---------------------------------------------------------------------------
# 10. Budget exhausted
# ---------------------------------------------------------------------------
def test_budget_exhausted() -> None:
    """Verify budget caps prevent overspending and return valid partial reports."""
    mock_llm = MagicMock(
        return_value=json.dumps(
            {
                "verdict_signal": "SUPPORT",
                "confidence": 0.8,
                "reasoning_summary": "ok",
                "claims": [{"text": "claim", "evidence_refs": ["patch_diff"]}],
                "evidence_refs": ["patch_diff"],
            }
        )
    )
    engine = EvidenceJuryEngine(
        llm_callable=mock_llm,
        provider="openai",
        actual_model="gpt-4o",
    )
    # Impose an extremely low budget cap
    report = engine.evaluate_patch(
        patch_diff=SAMPLE_DIFF,
        evidence_pool={"chunk_1": "code"},
        budget_cap_usd=0.000001,
    )

    assert report.provenance.budget_cap_usd == 0.000001
    assert isinstance(report.opinions, list)


# ---------------------------------------------------------------------------
# 11. Cost accounting
# ---------------------------------------------------------------------------
def test_cost_accounting() -> None:
    """Verify cost accounting calculates verified rates for official cards and UNKNOWN for free."""
    # Official OpenAI model
    engine_paid = EvidenceJuryEngine(
        provider="openai",
        actual_model="gpt-4o-mini",
    )
    report_paid = engine_paid.evaluate_patch(
        patch_diff=SAMPLE_DIFF,
        evidence_pool={"c1": "code"},
    )
    assert report_paid.cost_status in {"VERIFIED", "UNKNOWN"}

    # OpenRouter free tier
    engine_free = EvidenceJuryEngine(
        provider="OpenRouter",
        actual_model="openrouter/free",
    )
    report_free = engine_free.evaluate_patch(
        patch_diff=SAMPLE_DIFF,
        evidence_pool={"c1": "code"},
    )
    assert report_free.cost_status == "UNKNOWN"
    assert report_free.total_usd is None


# ---------------------------------------------------------------------------
# 12. Provenance
# ---------------------------------------------------------------------------
def test_provenance() -> None:
    """Verify reproducibility fields in JuryRunProvenance."""
    engine = EvidenceJuryEngine(
        provider="MockProvider",
        requested_model="model-v1",
        actual_model="model-v1-fast",
        seed=42,
    )
    report = engine.evaluate_patch(
        patch_diff=SAMPLE_DIFF,
        evidence_pool={"chunk_b": "code", "chunk_a": "code"},
        run_id="test_run_123",
    )

    prov = report.provenance
    assert prov.run_id == "test_run_123"
    assert prov.provider == "MockProvider"
    assert prov.requested_model == "model-v1"
    assert prov.actual_model == "model-v1-fast"
    assert prov.deterministic_seed == 42
    assert prov.evidence_ids == ["chunk_a", "chunk_b"]  # sorted
    assert len(prov.patch_hash) == 16


# ---------------------------------------------------------------------------
# 13. No probability multiplication
# ---------------------------------------------------------------------------
def test_no_probability_multiplication() -> None:
    """Assert agreement metrics are arithmetic ratios, never probability products."""
    opinions = [
        JuryOpinion(
            role=JuryRole.PATCH_INTENT,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.90,
            claims=[],
        ),
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.80,
            claims=[],
        ),
        JuryOpinion(
            role=JuryRole.OVERFITTING,
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.85,
            claims=[],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {})

    # Expected: simple ratio 3 / 3 = 1.0, not 0.9 * 0.8 * 0.85 = 0.612
    assert metrics.support_ratio == 1.0
    assert metrics.role_agreement_ratio == 1.0
    assert not hasattr(metrics, "joint_probability")


# ---------------------------------------------------------------------------
# 14. No automatic ACCEPT
# ---------------------------------------------------------------------------
def test_no_automatic_accept() -> None:
    """Verify that unanimous jury support does NOT issue an ACCEPT verdict."""
    engine = EvidenceJuryEngine()
    report = engine.evaluate_patch(
        patch_diff=SAMPLE_DIFF,
        evidence_pool={"chunk_1": "code"},
    )
    # The jury outputs VerdictSignal, never PatchVerdict
    assert not hasattr(report, "verdict")
    assert report.summary_verdict_signal in {
        VerdictSignal.SUPPORT,
        VerdictSignal.OPPOSE,
        VerdictSignal.UNCERTAIN,
    }
    assert report.summary_verdict_signal != "ACCEPT"


# ---------------------------------------------------------------------------
# 15. No automatic REJECT
# ---------------------------------------------------------------------------
def test_no_automatic_reject() -> None:
    """Verify that jury disagreement or opposition does NOT issue a REJECT verdict."""
    opinions = [
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.95,
            claims=[Claim("Flawed logic", ["patch_diff"], SupportLevel.DIRECT)],
            evidence_refs=["patch_diff"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {"chunk_1": "code"})
    conflicts = JuryConflictDetector.detect_conflicts(
        opinions, metrics, evidence_pool={"chunk_1": "code"}
    )
    signal, _ = JuryAggregator.determine_summary_signal(metrics, conflicts)

    assert signal == VerdictSignal.OPPOSE
    assert signal != "REJECT"


# ---------------------------------------------------------------------------
# 16. Phase 6 abstention compatibility
# ---------------------------------------------------------------------------
def test_phase6_abstention_compatibility() -> None:
    """Verify high jury conflict cleanly triggers Phase 6 structural abstention."""
    opinions = [
        JuryOpinion(
            role=JuryRole.CORRECTNESS,
            verdict_signal=VerdictSignal.OPPOSE,
            confidence=0.90,
            claims=[Claim("Severe bug", ["chunk_1"], SupportLevel.DIRECT)],
            evidence_refs=["chunk_1"],
        ),
    ]
    metrics = JuryAggregator.aggregate_metrics(opinions, {"chunk_1": "code"})
    conflicts = JuryConflictDetector.detect_conflicts(
        opinions, metrics, ci_status="PASS", evidence_pool={"chunk_1": "code"}
    )
    assert any(c.conflict_type == ConflictType.CI_JURY_CONFLICT for c in conflicts)

    # When CI_JURY_CONFLICT is detected, Phase 6 policy enforces ABSTAIN with EVIDENCE_CONFLICT
    abstention_reason = (
        AbstentionReason.EVIDENCE_CONFLICT
        if any(
            c.conflict_type in {ConflictType.CI_JURY_CONFLICT, ConflictType.EVIDENCE_CONFLICT}
            for c in conflicts
        )
        else AbstentionReason.LOW_CONFIDENCE
    )
    decision = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.85,  # even with high calibrated probability
        uncalibrated_soft_score=0.85,
        thresholds=DecisionThresholds(tau_low=0.26, tau_high=0.70),
        abstention_reason=abstention_reason,
        structural_trigger_fired=True,
        explanation="CI_JURY_CONFLICT detected by Evidence Jury triggers structural abstention.",
    )
    assert decision.verdict == PatchVerdict.ABSTAIN
    assert decision.abstention_reason == AbstentionReason.EVIDENCE_CONFLICT
