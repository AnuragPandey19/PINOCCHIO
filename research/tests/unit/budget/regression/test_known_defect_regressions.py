"""Regression tests locking in fixes for all historical defects."""

import pytest
from pinocchio_research.token_optimizer.optimizer import OptimizationOutcome, TokenOptimizer
from pinocchio.budget.scoring_and_knapsack import OptimizationStatus, ScoredChunk
from pinocchio.retrieve.evidence import OptimizerConfiguration
from pinocchio_research.token_optimizer import __version__
from pinocchio.retrieve.evidence import HAS_PINOCCHIO_DOWNSTREAM, TokenOptimizerPipelineConnector


class TestKnownDefectRegressions:
    """Verifies that none of the past blockers can regress."""

    def test_regression_decision_thresholds_no_pinocchio(self):
        """BLOCKER 1 Regression: TokenOptimizer() must instantiate cleanly without DecisionThresholds TypeError."""
        optimizer = TokenOptimizer()
        assert optimizer is not None
        assert optimizer.default_budget == 2000
        assert optimizer.default_config == OptimizerConfiguration.CONFIG_C

    def test_regression_non_silent_overflow_never_labeled_success(self):
        """BLOCKER 4 Regression: Overflows must never be marked SUCCESS_WITHIN_BUDGET."""
        optimizer = TokenOptimizer()
        chunks = [
            ScoredChunk("prot_1", "def protected_patch(): return 1", tokens=150, category="patch", is_protected=True, score=10.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.status != OptimizationStatus.SUCCESS_WITHIN_BUDGET
        assert outcome.status in (OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW, OptimizationStatus.RECOVERY_FAILED)
        assert outcome.is_compliant is False
        assert outcome.overflow_tokens == 50
        assert outcome.total_retained_tokens == 150
        assert len(outcome.selected_chunks) == 1

    def test_regression_lazy_tree_sitter_does_not_crash_on_import(self):
        """Tree-Sitter grammars must load on demand, not fail on top-level package import."""
        from pinocchio.ingest.ast.parser_registry import get_global_registry
        registry = get_global_registry()
        # Requesting python always works natively
        parsed = registry.parse("def f(): pass", "f.py", "python")
        assert len(parsed.functions) == 1

    def test_regression_zero_budget_with_protected_chunks(self):
        """Zero budget with protected chunks must report overflow, not zero tokens."""
        optimizer = TokenOptimizer()
        chunks = [
            ScoredChunk("p1", "content", tokens=80, category="patch", is_protected=True, score=5.0)
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=0)
        assert outcome.status == OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW
        assert outcome.total_retained_tokens == 80
        assert outcome.overflow_tokens == 80
        assert outcome.is_compliant is False

    def test_regression_effective_budget_tracked_in_pipeline(self):
        """Pipeline optimization result must track requested and effective budget."""
        optimizer = TokenOptimizer()
        res = optimizer.optimize_files(
            repo_files={"main.py": "def test(): return True\n"},
            token_budget=300,
            config=OptimizerConfiguration.CONFIG_C,
        )
        assert hasattr(res, "token_budget")
        assert hasattr(res, "effective_budget")
        assert res.token_budget == 300
        assert res.effective_budget >= 300
        assert res.is_compliant is True


