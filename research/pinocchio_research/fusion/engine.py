"""Grounded Evidence Fusion Engine for Phase 4.

Combines multi-layer verification evidence:
1. CI execution & semantic attribution (Phase 3)
2. Overfitting heuristic analysis (Phase 1)
3. LLM patch understanding & RAG context retention (Steps 1–3)

Produces an interpretable, uncalibrated soft_score with full rationale breakdown.
Does NOT compute probabilities or issue final patch verdicts.
"""

from __future__ import annotations

from pinocchio_research.analysis.overfitting import OverfittingReport
from pinocchio_research.execution.models import AttributedExecutionEvidence, CIExecutionOutcome
from pinocchio.core.fusion_models import EvidenceBreakdown, FusedEvidenceReport, LayerContribution
from pinocchio_research.pruning.pruner import PruningReport
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding


class GroundedEvidenceFusionEngine:
    """Minimal, interpretable baseline evidence fusion engine."""

    DEFAULT_WEIGHTS: dict[str, float] = {
        "ci": 0.45,
        "overfitting": 0.35,
        "llm_rag": 0.20,
    }

    def __init__(self, weights: dict[str, float] | None = None) -> None:
        self.weights = dict(weights or self.DEFAULT_WEIGHTS)

    def fuse_evidence(
        self,
        ci_evidence: AttributedExecutionEvidence | None = None,
        overfitting_report: OverfittingReport | None = None,
        overfitting_score: float | None = None,
        understanding: PatchUnderstanding | None = None,
        pruning_report: PruningReport | None = None,
    ) -> FusedEvidenceReport:
        """Combine available evidence layers into an uncalibrated composite soft_score.

        Strict Boundaries:
        - Output soft_score is an interpretable heuristic composite, NOT a probability.
        - No verdicts (ACCEPT / REJECT) are produced.
        - Calibration is deferred to Phase 5.
        """
        rationale_steps: list[str] = []
        layer_contribs: dict[str, LayerContribution] = {}

        # 1. CI Execution Layer
        if ci_evidence is not None:
            raw_ci = 1.0 if ci_evidence.candidate_outcome == CIExecutionOutcome.PASS else 0.0
            if ci_evidence.candidate_outcome == CIExecutionOutcome.PASS:
                ci_signal = 1.0
                ci_msg = "CI suite passed cleanly on candidate patch (+evidence)."
            elif ci_evidence.is_patch_attributable:
                ci_signal = 0.0
                ci_msg = (
                    f"Patch-attributable execution failure ({ci_evidence.attribution_category}): "
                    f"{ci_evidence.attribution_reason} (-evidence)."
                )
            else:
                # Non-attributable event (pre-existing baseline failure, infra, dependency, timeout)
                ci_signal = 0.5
                ci_msg = (
                    f"Non-attributable execution event ({ci_evidence.attribution_category}): "
                    f"unpenalized neutral evidence (0.50)."
                )

            rationale_steps.append(f"[CI Layer] {ci_msg}")
            layer_contribs["ci"] = LayerContribution(
                layer_name="ci",
                raw_value=raw_ci,
                normalized_signal=ci_signal,
                weight=self.weights.get("ci", 0.45),
                weighted_contribution=0.0,  # Will be normalized below
                rationale=ci_msg,
            )

        # 2. Overfitting Analysis Layer
        eff_overfit: float | None = None
        if overfitting_report is not None:
            eff_overfit = overfitting_report.overfitting_score
        elif overfitting_score is not None:
            eff_overfit = overfitting_score

        if eff_overfit is not None:
            clamped_overfit = min(max(eff_overfit, 0.0), 1.0)
            overfit_signal = round(1.0 - clamped_overfit, 4)
            overfit_msg = (
                f"Overfitting heuristic score {clamped_overfit:.3f} mapped to "
                f"{overfit_signal:.3f} clean signal."
            )
            rationale_steps.append(f"[Overfitting Layer] {overfit_msg}")
            layer_contribs["overfitting"] = LayerContribution(
                layer_name="overfitting",
                raw_value=clamped_overfit,
                normalized_signal=overfit_signal,
                weight=self.weights.get("overfitting", 0.35),
                weighted_contribution=0.0,
                rationale=overfit_msg,
            )

        available_layers = {
            "ci": ci_evidence is not None,
            "overfitting": eff_overfit is not None,
            "llm_rag": understanding is not None,
        }

        # 3. LLM / RAG Context Layer
        if understanding is not None:
            raw_conf = min(max(understanding.confidence, 0.0), 1.0)
            if pruning_report is not None and pruning_report.chunks_before > 0:
                retention = pruning_report.protected_chunks_kept / max(
                    1, pruning_report.protected_chunks_kept + pruning_report.pruned_chunks_count
                )
                rag_signal = round(min(max(0.70 * raw_conf + 0.30 * retention, 0.0), 1.0), 4)
                rag_msg = (
                    f"LLM/RAG evidence contribution: confidence ({raw_conf:.2f}) "
                    f"combined with retention ratio ({retention:.2f}) -> {rag_signal:.3f}."
                )
            else:
                rag_signal = raw_conf
                rag_msg = (
                    f"LLM/RAG evidence contribution: self-reported patch understanding confidence: "
                    f"{rag_signal:.3f}."
                )

            rationale_steps.append(f"[LLM/RAG Layer] {rag_msg}")
            layer_contribs["llm_rag"] = LayerContribution(
                layer_name="llm_rag",
                raw_value=raw_conf,
                normalized_signal=rag_signal,
                weight=self.weights.get("llm_rag", 0.20),
                weighted_contribution=0.0,
                rationale=rag_msg,
            )

        # Handle edge case where no evidence layers were provided
        if not layer_contribs:
            default_breakdown = EvidenceBreakdown(
                ci_layer=None,
                overfitting_layer=None,
                llm_rag_layer=None,
                active_layers_count=0,
                available_layers=available_layers,
                step_by_step_rationale=["No evidence layers provided; defaulting to neutral 0.50."],
            )
            return FusedEvidenceReport(
                soft_score=0.50,
                breakdown=default_breakdown,
                has_ci_evidence=False,
                is_patch_attributable_regression=False,
                overfitting_score=None,
                llm_understanding_confidence=None,
                summary_explanation="No evidence available; uncalibrated neutral score.",
                available_layers=available_layers,
                is_calibrated=False,
            )

        # Dynamic weight normalization across active layers
        total_active_weight = sum(lc.weight for lc in layer_contribs.values())
        if total_active_weight <= 0:
            total_active_weight = 1.0

        normalized_layers: dict[str, LayerContribution] = {}
        weighted_sum = 0.0

        for name, lc in layer_contribs.items():
            norm_weight = round(lc.weight / total_active_weight, 4)
            weighted_contrib = round(norm_weight * lc.normalized_signal, 4)
            weighted_sum += weighted_contrib
            normalized_layers[name] = LayerContribution(
                layer_name=lc.layer_name,
                raw_value=lc.raw_value,
                normalized_signal=lc.normalized_signal,
                weight=norm_weight,
                weighted_contribution=weighted_contrib,
                rationale=lc.rationale,
            )

        composite_soft_score = round(min(max(weighted_sum, 0.0), 1.0), 4)
        rationale_steps.append(
            f"[Composite] Weighted fusion across {len(normalized_layers)} layers "
            f"yields uncalibrated soft_score={composite_soft_score:.4f}."
        )

        breakdown = EvidenceBreakdown(
            ci_layer=normalized_layers.get("ci"),
            overfitting_layer=normalized_layers.get("overfitting"),
            llm_rag_layer=normalized_layers.get("llm_rag"),
            active_layers_count=len(normalized_layers),
            available_layers=available_layers,
            step_by_step_rationale=rationale_steps,
        )

        is_regression = bool(ci_evidence and ci_evidence.is_patch_attributable)
        summary = (
            f"Grounded fusion: soft_score={composite_soft_score:.4f} "
            f"(active layers: {list(normalized_layers.keys())}, "
            f"ci_attributable_regression={is_regression}). Uncalibrated."
        )

        return FusedEvidenceReport(
            soft_score=composite_soft_score,
            breakdown=breakdown,
            has_ci_evidence="ci" in normalized_layers,
            is_patch_attributable_regression=is_regression,
            overfitting_score=eff_overfit,
            llm_understanding_confidence=(understanding.confidence if understanding else None),
            summary_explanation=summary,
            available_layers=available_layers,
            is_calibrated=False,
        )
