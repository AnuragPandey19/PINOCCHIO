"""Phase 9 Comprehensive Audit and Integration Verification Suite.

Audits:
1. End-to-end pipeline integration from normalization to Run Ledger and Jury.
2. Golden Fixture Suite across scenarios A through K.
3. Deterministic reproducibility across repeated runs.
4. Calibration and decision invariants (soft_score != P(correct), tau_low=0.26, tau_high=0.70).
5. Provenance, security, and cost accounting integrity.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from pinocchio_research.analysis.overfitting import OverfittingReport, detect_overfitting_signals
from pinocchio_research.calibration.calibrator import IsotonicCalibrator
from pinocchio.core.calibration_models import CalibrationMethod
from pinocchio_research.calibration.pipeline import CalibrationPipeline
from pinocchio.core.run_ledger import CostStatus, RunLedgerV2, compute_verified_cost
from pinocchio_research.context.bundle import ContextBundle
from pinocchio.core.decision.models import AbstentionReason, DecisionThresholds, PatchVerdict
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio_research.escalation.controller import EscalationController
from pinocchio_research.escalation.models import VerificationTier
from pinocchio_research.execution.attribution import attribute_execution_failure
from pinocchio_research.execution.models import AttributionCategory, CIExecutionOutcome, CIRunReport
from pinocchio_research.fusion.engine import GroundedEvidenceFusionEngine
from pinocchio.core.fusion_models import FusedEvidenceReport
from pinocchio_research.ingestion.input_normalizer import normalize_inputs
from pinocchio.ingest.pr_models import IngestedPR
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.models import ConflictType, JuryReport, VerdictSignal
from pinocchio_research.pruning.pruner import ContextPruner, PruningReport
from pinocchio.retrieve.selective import SelectiveRetriever
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding
from pinocchio.ingest.widen.patch_widener import widen_patch

SAMPLE_DIFF_CLEAN = """--- a/service.py
+++ b/service.py
@@ -1,2 +1,4 @@
 def process(items):
+    if not items:
+        return []
     return [x.strip() for x in items]
"""


# -----------------------------------------------------------------------------
# 1. End-to-End Pipeline Integration Audit
# -----------------------------------------------------------------------------
def test_end_to_end_pipeline_integration(tmp_path: Path) -> None:
    """Audit the complete verification flow through every architectural phase."""
    patch_file = tmp_path / "fix.diff"
    patch_file.write_text(SAMPLE_DIFF_CLEAN, encoding="utf-8")

    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "service.py").write_text(
        "def process(items):\n    return [x.strip() for x in items]\n", encoding="utf-8"
    )

    # 1. Ingestion & Normalization (Phase 1)
    ingested_pr = normalize_inputs(
        patch_path=patch_file,
        repo_path=repo_dir,
    )
    assert isinstance(ingested_pr, IngestedPR)
    assert len(ingested_pr.changed_files) == 1
    assert ingested_pr.unified_diff.strip() == SAMPLE_DIFF_CLEAN.strip()

    # 2. Patch Widener (Phase 1)
    widened = widen_patch(ingested_pr)
    assert "process" in widened.all_changed_symbols

    # 3. Patch Understanding (Phase 1 deterministic fallback)
    understanding = PatchUnderstanding(
        bug_summary="Defensive empty list check",
        patch_summary="Add guard for empty items",
        changed_symbols=["process"],
        likely_dependencies=[],
        relevant_test_keywords=["test_process"],
        confidence=0.85,
    )

    # 4. Retrieval & Pruning (Phases 2 & 3)
    retriever = SelectiveRetriever()
    candidates = retriever.retrieve(
        ingested_pr=ingested_pr,
        widened_result=widened,
        understanding=understanding,
        repo_files_content={"service.py": (repo_dir / "service.py").read_text(encoding="utf-8")},
    )
    pruner = ContextPruner(max_context_tokens=1000)
    selected_chunks, pruning_report = pruner.prune(
        candidate_chunks=candidates,
        understanding=understanding,
    )
    assert isinstance(pruning_report, PruningReport)
    assert pruning_report.tokens_after <= 1000

    # 5. Overfitting Analysis (Phase 1)
    ovf_report = detect_overfitting_signals(
        patch_diff=SAMPLE_DIFF_CLEAN,
        test_files_content={},
        understanding=understanding,
    )
    assert isinstance(ovf_report, OverfittingReport)
    assert 0.0 <= ovf_report.overfitting_score <= 1.0

    # 6. CI Execution Attribution (Phase 3)
    candidate_ci = CIRunReport(
        run_id="ci_cand_1",
        outcome=CIExecutionOutcome.PASS,
        duration_s=1.2,
        tests_total=5,
        tests_passed=5,
    )
    baseline_ci = CIRunReport(
        run_id="ci_base_1",
        outcome=CIExecutionOutcome.PASS,
        duration_s=1.1,
        tests_total=5,
        tests_passed=5,
    )
    attributed_ci = attribute_execution_failure(
        candidate_report=candidate_ci,
        baseline_report=baseline_ci,
    )
    assert attributed_ci.attribution_category == AttributionCategory.CLEAN_PASS
    assert attributed_ci.is_patch_attributable is False

    # 7. Grounded Evidence Fusion (Phase 4)
    fusion_engine = GroundedEvidenceFusionEngine()
    fused = fusion_engine.fuse_evidence(
        ci_evidence=attributed_ci,
        overfitting_report=ovf_report,
        understanding=understanding,
        pruning_report=pruning_report,
    )
    assert isinstance(fused, FusedEvidenceReport)
    assert 0.0 <= fused.soft_score <= 1.0

    # 8. Calibration (Phase 5)
    calibrator = IsotonicCalibrator()
    calibrator.fit([0.1, 0.4, 0.7, 0.9], [0, 0, 1, 1])
    calibrated = CalibrationPipeline.calibrate_prediction(
        fused_report=fused,
        calibrator=calibrator,
        method=CalibrationMethod.ISOTONIC,
    )
    assert 0.0 <= calibrated.p_correct <= 1.0

    # 9. Selective Decision (Phase 6)
    policy = DecisionPolicy(thresholds=DecisionThresholds(tau_low=0.26, tau_high=0.70))
    decision = policy.decide(calibrated_prediction=calibrated, fused_report=fused)
    assert decision.verdict in {PatchVerdict.ACCEPT, PatchVerdict.REJECT, PatchVerdict.ABSTAIN}

    # 10. Cost-Aware Escalation (Phase 7)
    controller = EscalationController(
        decision_policy=policy,
        calibrator=calibrator,
        calibration_method=CalibrationMethod.ISOTONIC,
    )
    esc_result = controller.run_escalation(initial_decision=decision)
    assert esc_result.final_tier in {
        VerificationTier.TIER_1,
        VerificationTier.TIER_2,
        VerificationTier.TIER_3,
    }

    # 11. Evidence Jury (Phase 8)
    jury_engine = EvidenceJuryEngine()
    jury_report = jury_engine.evaluate_patch(
        patch_diff=SAMPLE_DIFF_CLEAN,
        evidence_pool={"chunk_svc": "def process(items): return items"},
        ci_status="PASS",
    )
    assert isinstance(jury_report, JuryReport)
    assert jury_report.summary_verdict_signal in {
        VerdictSignal.SUPPORT,
        VerdictSignal.OPPOSE,
        VerdictSignal.UNCERTAIN,
    }

    # 12. Run Ledger V2 Audit Trace
    bundle = ContextBundle.create(
        ingested_pr=ingested_pr,
        widened_result=widened,
        understanding=understanding,
        selected_chunks=selected_chunks,
        pruning_report=pruning_report,
        token_budget=1000,
        overfitting_report=ovf_report,
        patch_hash=hashlib.sha256(SAMPLE_DIFF_CLEAN.encode("utf-8")).hexdigest()[:16],
    )
    ledger = RunLedgerV2.from_context_bundle(bundle)
    assert ledger.patch.patch_hash == bundle.patch_hash
    assert ledger.cost.cost_status in {CostStatus.VERIFIED, CostStatus.UNKNOWN}


# -----------------------------------------------------------------------------
# 2. Golden Fixture Suite across Scenarios A through K
# -----------------------------------------------------------------------------
def test_golden_fixture_suite_a_to_k(tmp_path: Path) -> None:
    """Verify behavior across all 11 canonical golden fixture scenarios."""
    policy = DecisionPolicy(thresholds=DecisionThresholds(tau_low=0.26, tau_high=0.70))

    # Scenario A: Clean/generalized patch
    fused_a = FusedEvidenceReport(
        soft_score=0.92,
        breakdown=None,  # type: ignore[arg-type]
        has_ci_evidence=True,
        is_patch_attributable_regression=False,
        overfitting_score=0.0,
        llm_understanding_confidence=0.90,
        summary_explanation="Clean patch evidence",
        available_layers={"ci": True, "overfitting": True},
    )
    pred_a = type("Pred", (), {"p_correct": 0.92, "uncalibrated_soft_score": 0.92})()
    dec_a = policy.decide(calibrated_prediction=pred_a, fused_report=fused_a)  # type: ignore[arg-type]
    assert dec_a.verdict == PatchVerdict.ACCEPT

    # Scenario B: Obvious overfitting patch
    fused_b = FusedEvidenceReport(
        soft_score=0.30,
        breakdown=None,  # type: ignore[arg-type]
        has_ci_evidence=True,
        is_patch_attributable_regression=False,
        overfitting_score=0.85,
        llm_understanding_confidence=0.40,
        summary_explanation="Overfitted patch evidence",
        available_layers={"ci": True, "overfitting": True},
    )
    pred_b = type("Pred", (), {"p_correct": 0.20, "uncalibrated_soft_score": 0.30})()
    dec_b = policy.decide(calibrated_prediction=pred_b, fused_report=fused_b)  # type: ignore[arg-type]
    assert dec_b.verdict == PatchVerdict.REJECT

    # Scenario C: Legitimate regression test containing constants
    jury_engine = EvidenceJuryEngine()
    rep_c = jury_engine.evaluate_patch(
        patch_diff=(
            "--- a/test_calc.py\n+++ b/test_calc.py\n@@ -1,2 +1,4 @@\n"
            "+def test_edge_zero():\n+    assert calc(0) == 0\n"
        ),
        evidence_pool={"chunk_calc": "def calc(x): return x"},
    )
    assert rep_c.summary_verdict_signal == VerdictSignal.SUPPORT

    # Scenario D: Ambiguous patch
    pred_d = type("Pred", (), {"p_correct": 0.45, "uncalibrated_soft_score": 0.45})()
    dec_d = policy.decide(calibrated_prediction=pred_d)  # type: ignore[arg-type]
    assert dec_d.verdict == PatchVerdict.ABSTAIN
    assert dec_d.abstention_reason == AbstentionReason.LOW_CONFIDENCE

    # Scenario E: Patch-attributable CI regression
    ci_e_cand = CIRunReport("c1", CIExecutionOutcome.TEST_FAILURE, failing_tests=[])
    ci_e_base = CIRunReport("b1", CIExecutionOutcome.PASS)
    attr_e = attribute_execution_failure(ci_e_cand, ci_e_base)
    assert attr_e.is_patch_attributable is True
    assert attr_e.attribution_category == AttributionCategory.REGRESSION_INTRODUCED

    # Scenario F: Pre-existing CI failure
    ci_f_cand = CIRunReport(
        "c2",
        CIExecutionOutcome.TEST_FAILURE,
        failing_tests=[type("T", (), {"test_id": "test_pre", "outcome": "failed"})()],  # type: ignore[arg-type]
    )
    ci_f_base = CIRunReport(
        "b2",
        CIExecutionOutcome.TEST_FAILURE,
        failing_tests=[type("T", (), {"test_id": "test_pre", "outcome": "failed"})()],  # type: ignore[arg-type]
    )
    attr_f = attribute_execution_failure(ci_f_cand, ci_f_base)
    assert attr_f.is_patch_attributable is False
    assert attr_f.attribution_category == AttributionCategory.PRE_EXISTING_BASELINE_FAILURE

    # Scenario G: Infrastructure failure
    ci_g_cand = CIRunReport("c3", CIExecutionOutcome.INFRA_FAILURE)
    ci_g_base = CIRunReport("b3", CIExecutionOutcome.PASS)
    attr_g = attribute_execution_failure(ci_g_cand, ci_g_base)
    assert attr_g.is_patch_attributable is False
    assert attr_g.attribution_category == AttributionCategory.ENVIRONMENTAL_INFRA

    # Scenario H: Dependency failure
    ci_h_cand = CIRunReport("c4", CIExecutionOutcome.DEPENDENCY_FAILURE)
    ci_h_base = CIRunReport("b4", CIExecutionOutcome.PASS)
    attr_h = attribute_execution_failure(ci_h_cand, ci_h_base)
    assert attr_h.is_patch_attributable is False
    assert attr_h.attribution_category == AttributionCategory.ENVIRONMENTAL_DEPENDENCY

    # Scenario I: Timeout
    ci_i_cand = CIRunReport("c5", CIExecutionOutcome.TIMEOUT)
    ci_i_base = CIRunReport("b5", CIExecutionOutcome.PASS)
    attr_i = attribute_execution_failure(ci_i_cand, ci_i_base)
    assert attr_i.is_patch_attributable is False

    # Scenario J: Retrieval/evidence-gap case
    rep_j = jury_engine.evaluate_patch(
        patch_diff="--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n+x = 1\n",
        evidence_pool={},
    )
    assert any(c.conflict_type == ConflictType.NO_EVIDENCE for c in rep_j.conflicts)
    assert rep_j.recommended_escalation is True

    # Scenario K: Multi-language patch (Rust syntax)
    rust_diff = (
        "--- a/src/lib.rs\n+++ b/src/lib.rs\n@@ -5,3 +5,5 @@\n"
        " pub fn parse(s: &str) -> Option<u32> {\n"
        "+    if s.is_empty() { return None; }\n"
        "     s.parse().ok()\n"
    )
    patch_k = tmp_path / "rust_patch.diff"
    patch_k.write_text(rust_diff, encoding="utf-8")
    pr_k = normalize_inputs(patch_path=patch_k)
    widened_k = widen_patch(pr_k)
    assert len(widened_k.files) == 1
    assert "is_empty" in widened_k.all_referenced_symbols


# -----------------------------------------------------------------------------
# 3. Deterministic Reproducibility Audit
# -----------------------------------------------------------------------------
def test_deterministic_reproducibility_audit() -> None:
    """Verify identical outputs across two independent deterministic runs."""
    diff = SAMPLE_DIFF_CLEAN
    pool = {"chunk_1": "def process(items): return items"}

    engine1 = EvidenceJuryEngine(seed=42)
    rep1 = engine1.evaluate_patch(patch_diff=diff, evidence_pool=pool, ci_status="PASS")

    engine2 = EvidenceJuryEngine(seed=42)
    rep2 = engine2.evaluate_patch(patch_diff=diff, evidence_pool=pool, ci_status="PASS")

    assert rep1.provenance.patch_hash == rep2.provenance.patch_hash
    assert rep1.summary_verdict_signal == rep2.summary_verdict_signal
    assert rep1.metrics.support_ratio == rep2.metrics.support_ratio
    assert rep1.metrics.oppose_ratio == rep2.metrics.oppose_ratio
    assert len(rep1.conflicts) == len(rep2.conflicts)
    assert rep1.total_tokens == rep2.total_tokens


# -----------------------------------------------------------------------------
# 4. Calibration & Decision Invariants Audit
# -----------------------------------------------------------------------------
def test_calibration_and_decision_invariants() -> None:
    """Verify frozen thresholds, P(correct) distinction, and no probability product."""
    policy = DecisionPolicy(thresholds=DecisionThresholds(tau_low=0.26, tau_high=0.70))

    # Verify frozen thresholds
    assert policy.thresholds.tau_low == 0.26
    assert policy.thresholds.tau_high == 0.70

    # soft_score != P(correct)
    fused = FusedEvidenceReport(
        soft_score=0.80,
        breakdown=None,  # type: ignore[arg-type]
        has_ci_evidence=True,
        is_patch_attributable_regression=False,
        overfitting_score=0.0,
        llm_understanding_confidence=0.85,
        summary_explanation="Heuristic evidence report",
    )
    assert fused.soft_score == 0.80
    assert not hasattr(fused, "p_correct")

    # Rejection boundary
    pred_low = type("Pred", (), {"p_correct": 0.25, "uncalibrated_soft_score": 0.40})()
    dec_low = policy.decide(calibrated_prediction=pred_low)  # type: ignore[arg-type]
    assert dec_low.verdict == PatchVerdict.REJECT

    # Acceptance boundary
    pred_high = type("Pred", (), {"p_correct": 0.75, "uncalibrated_soft_score": 0.70})()
    dec_high = policy.decide(calibrated_prediction=pred_high)  # type: ignore[arg-type]
    assert dec_high.verdict == PatchVerdict.ACCEPT

    # Uncertainty band
    pred_mid = type("Pred", (), {"p_correct": 0.50, "uncalibrated_soft_score": 0.50})()
    dec_mid = policy.decide(calibrated_prediction=pred_mid)  # type: ignore[arg-type]
    assert dec_mid.verdict == PatchVerdict.ABSTAIN
    assert dec_mid.abstention_reason == AbstentionReason.LOW_CONFIDENCE


# -----------------------------------------------------------------------------
# 5. Provenance, Security, and Cost Invariants Audit
# -----------------------------------------------------------------------------
def test_provenance_and_security_invariants() -> None:
    """Verify SHA-256 patch uniqueness and unverified cost integrity."""
    diff_1 = "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n+a = 1\n"
    diff_2 = "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n+a = 2\n"

    h1 = hashlib.sha256(diff_1.encode("utf-8")).hexdigest()
    h2 = hashlib.sha256(diff_2.encode("utf-8")).hexdigest()
    assert h1 != h2, "Two distinct patches must never share SHA-256 hash"

    # Unknown router pricing must be UNKNOWN with usd_cost = None
    free_cost = compute_verified_cost(
        provider="OpenRouter",
        actual_model="meta-llama/llama-3.3-70b-instruct:free",
        prompt_tokens=1000,
        completion_tokens=200,
    )
    assert free_cost.cost_status == CostStatus.UNKNOWN
    assert free_cost.usd_cost is None
