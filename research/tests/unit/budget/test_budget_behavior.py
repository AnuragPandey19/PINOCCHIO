"""Tests for protected evidence budget enforcement and structured outcome tracking."""

from unittest.mock import patch
import pytest

from pinocchio_research.token_optimizer.optimizer import OptimizationOutcome, TokenOptimizer
from pinocchio.budget.scoring_and_knapsack import (
    OptimizationStatus,
    RecoveryAction,
    RecoveryResult,
    ScoredChunk,
)
from pinocchio.budget.scoring_and_knapsack import (
    BudgetConflictException,
    execute_protected_recovery_sequence,
)


class TestBudgetBehavior:
    """Verifies all 10 required protected evidence and budget recovery invariants."""

    @pytest.fixture
    def optimizer(self) -> TokenOptimizer:
        return TokenOptimizer()

    # 1. Protected evidence below budget
    def test_case1_protected_below_budget(self, optimizer: TokenOptimizer) -> None:
        chunks = [
            ScoredChunk("p1", "def fix(): pass", tokens=60, category="patch", is_protected=True, score=10.0),
            ScoredChunk("a1", "def aux(): pass", tokens=30, category="caller", is_protected=False, score=5.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.status == OptimizationStatus.SUCCESS_WITHIN_BUDGET
        assert outcome.is_compliant is True
        assert outcome.total_retained_tokens == 90
        assert outcome.budget == 100
        assert outcome.effective_budget == 100
        assert outcome.overflow_tokens == 0
        assert len(outcome.selected_chunks) == 2
        assert any(c.chunk_id == "p1" for c in outcome.selected_chunks)
        assert any(c.chunk_id == "a1" for c in outcome.selected_chunks)

    # 2. Protected evidence exactly equal to budget
    def test_case2_protected_equal_to_budget(self, optimizer: TokenOptimizer) -> None:
        chunks = [
            ScoredChunk("p1", "def fix(): pass", tokens=100, category="patch", is_protected=True, score=10.0),
            ScoredChunk("a1", "def aux(): pass", tokens=20, category="caller", is_protected=False, score=5.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.status == OptimizationStatus.SUCCESS_WITHIN_BUDGET
        assert outcome.is_compliant is True
        assert outcome.total_retained_tokens == 100
        assert outcome.budget == 100
        assert outcome.effective_budget == 100
        assert outcome.overflow_tokens == 0
        assert len(outcome.selected_chunks) == 1
        assert outcome.selected_chunks[0].chunk_id == "p1"

    # 3. Protected evidence above budget, recovery successful (non-protected pruned to fit)
    def test_case3_recovery_successful_pruning_aux(self, optimizer: TokenOptimizer) -> None:
        # Protected is 80, aux is 50. Total 130 > 100.
        # But protected fits alone (80 <= 100). Recovery prunes aux.
        chunks = [
            ScoredChunk("p1", "def fix(): pass", tokens=80, category="patch", is_protected=True, score=10.0),
            ScoredChunk("a1", "def aux(): pass", tokens=50, category="caller", is_protected=False, score=2.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.status == OptimizationStatus.SUCCESS_WITHIN_BUDGET
        assert outcome.is_compliant is True
        assert outcome.total_retained_tokens == 80
        assert outcome.budget == 100
        assert outcome.effective_budget == 100
        assert outcome.overflow_tokens == 0
        assert len(outcome.selected_chunks) == 1
        assert outcome.selected_chunks[0].chunk_id == "p1"

    # 4. Protected evidence above budget, recovery unsuccessful
    def test_case4_protected_above_budget_recovery_unsuccessful(self, optimizer: TokenOptimizer) -> None:
        # Protected is 300, budget is 100.
        chunks = [
            ScoredChunk("p1", "def fix(): pass", tokens=300, category="patch", is_protected=True, score=10.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.status in (OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW, OptimizationStatus.RECOVERY_FAILED)
        assert outcome.is_compliant is False
        assert outcome.total_retained_tokens == 300
        assert outcome.budget == 100
        assert outcome.overflow_tokens == 200
        assert len(outcome.selected_chunks) == 1
        assert outcome.selected_chunks[0].chunk_id == "p1"
        assert outcome.status != OptimizationStatus.SUCCESS_WITHIN_BUDGET

    # 5. Recovery returns no bundles
    def test_case5_recovery_returns_no_bundles(self, optimizer: TokenOptimizer) -> None:
        chunks = [
            ScoredChunk("p1", "def fix(): pass", tokens=150, category="patch", is_protected=True, score=10.0),
        ]
        empty_rec = RecoveryResult(
            status=OptimizationStatus.RECOVERY_FAILED,
            effective_budget=100,
            bundles=[],
            recovery_action=None,
            conflict_reason="Simulated empty bundle failure",
        )
        with patch("pinocchio_research.token_optimizer.optimizer.execute_protected_recovery_sequence", return_value=empty_rec):
            outcome = optimizer.optimize_chunks(chunks, token_budget=100)

            # Invariant: Never silently drop protected chunks even if recovery returns []
            assert outcome.status == OptimizationStatus.RECOVERY_FAILED
            assert outcome.is_compliant is False
            assert outcome.total_retained_tokens == 150
            assert outcome.overflow_tokens == 50
            assert len(outcome.selected_chunks) == 1
            assert outcome.selected_chunks[0].chunk_id == "p1"
            assert outcome.recovery_action is not None

    # 6. Zero budget with protected evidence
    def test_case6_zero_budget_with_protected_evidence(self, optimizer: TokenOptimizer) -> None:
        chunks = [
            ScoredChunk("p1", "def fix(): pass", tokens=75, category="patch", is_protected=True, score=5.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=0)

        assert outcome.status == OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW
        assert outcome.is_compliant is False
        assert outcome.total_retained_tokens == 75
        assert outcome.budget == 0
        assert outcome.effective_budget == 0
        assert outcome.overflow_tokens == 75
        assert len(outcome.selected_chunks) == 1
        assert outcome.selected_chunks[0].chunk_id == "p1"

    # 7. Zero budget without protected evidence
    def test_case7_zero_budget_without_protected_evidence(self, optimizer: TokenOptimizer) -> None:
        chunks = [
            ScoredChunk("a1", "def aux(): pass", tokens=50, category="caller", is_protected=False, score=2.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=0)

        assert outcome.status == OptimizationStatus.SUCCESS_WITHIN_BUDGET
        assert outcome.is_compliant is True
        assert outcome.total_retained_tokens == 0
        assert outcome.budget == 0
        assert outcome.effective_budget == 0
        assert outcome.overflow_tokens == 0
        assert len(outcome.selected_chunks) == 0

    # 8. Multiple bundles required (BUNDLE_SPLIT_REQUIRED)
    def test_case8_multiple_bundles_required(self, optimizer: TokenOptimizer) -> None:
        # Two protected chunks of 60 tokens each in budget of 80.
        # Neither exceeds 80, but combined (120) > 80.
        # Can be split into 2 independent valid bundles [p1] and [p2], each <= 80 tokens.
        chunks = [
            ScoredChunk("p1", "def fix_a(): pass", tokens=60, category="patch", is_protected=True, score=10.0),
            ScoredChunk("p2", "def fix_b(): pass", tokens=60, category="patch", is_protected=True, score=8.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=80)

        assert outcome.status == OptimizationStatus.BUNDLE_SPLIT_REQUIRED
        assert len(outcome.bundles) == 2
        for b in outcome.bundles:
            assert sum(c.tokens for c in b) <= 80
        assert outcome.total_retained_tokens <= 80
        assert outcome.overflow_tokens == 0

    # 9. Dynamic budget escalation
    def test_case9_dynamic_budget_escalation(self, optimizer: TokenOptimizer) -> None:
        # Single chunk of 150 tokens in 100 budget.
        # Escalation allows +4000 headroom -> effective budget 4100.
        chunks = [
            ScoredChunk("p1", "def fix(): pass", tokens=150, category="patch", is_protected=True, score=10.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.status == OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW
        assert outcome.is_compliant is False
        assert outcome.budget == 100
        assert outcome.effective_budget >= 150
        assert outcome.overflow_tokens == 50
        assert outcome.total_retained_tokens == 150
        assert outcome.recovery_action is not None

    # 10. Actual retained token count exceeds requested budget
    def test_case10_actual_retained_exceeds_requested_budget(self, optimizer: TokenOptimizer) -> None:
        # Single chunk of 180 tokens cannot be split into bundles <= 100
        chunks = [
            ScoredChunk("p1", "def fix_large(): pass", tokens=180, category="patch", is_protected=True, score=10.0),
        ]
        # Requested budget = 100, Retained = 180 -> Overflow = 80
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.total_retained_tokens > outcome.budget
        assert outcome.total_retained_tokens == 180
        assert outcome.overflow_tokens == outcome.total_retained_tokens - outcome.budget
        assert outcome.overflow_tokens == 80
        # Invariant: Must NEVER be labeled SUCCESS_WITHIN_BUDGET
        assert outcome.status != OptimizationStatus.SUCCESS_WITHIN_BUDGET
        assert outcome.is_compliant is False
        # Invariant: Provenance preserved
        for chunk in outcome.selected_chunks:
            assert chunk.is_protected is True
            assert chunk.tokens == 180
            assert chunk.category == "patch"
