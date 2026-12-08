"""Stress, determinism, and high-load reliability tests."""

import time
import pytest
from pinocchio_research.token_optimizer.optimizer import OptimizationOutcome, TokenOptimizer
from pinocchio.budget.scoring_and_knapsack import OptimizationStatus, ScoredChunk
from pinocchio.retrieve.evidence import OptimizerConfiguration
from pinocchio.budget.scoring_and_knapsack import (
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
)


class TestReliabilityAndStress:
    """Verifies deterministic behavior, scaling, and high-load stability."""

    def test_repeated_runs_determinism(self):
        """10 repeated runs on identical chunk pools must produce bit-for-bit identical outcomes."""
        chunks = [
            ScoredChunk(f"c_{i}", f"content_{i}", tokens=(i * 19) % 120 + 10, category="caller", is_protected=(i % 5 == 0), score=(i * 1.3) % 15)
            for i in range(50)
        ]
        optimizer = TokenOptimizer()

        first_res = optimizer.optimize_chunks(chunks, token_budget=500)
        first_selected_ids = [c.chunk_id for c in first_res.selected_chunks]

        for _ in range(9):
            repeat_res = optimizer.optimize_chunks(chunks, token_budget=500)
            repeat_selected_ids = [c.chunk_id for c in repeat_res.selected_chunks]
            assert repeat_selected_ids == first_selected_ids
            assert repeat_res.total_retained_tokens == first_res.total_retained_tokens
            assert repeat_res.total_score == first_res.total_score
            assert repeat_res.status == first_res.status

    def test_large_input_handling_500_items(self):
        """500 candidate items evaluated against 3,000 token budget must complete in < 150ms."""
        items = [
            ScoredChunk(f"item_{i}", f"content_{i}", tokens=(i * 11) % 90 + 5, category="caller", is_protected=False, score=(i * 2.1) % 20 + 0.5)
            for i in range(500)
        ]
        t0 = time.perf_counter()
        selected, discarded, score = solve_greedy_density_knapsack(items, 3000)
        duration_ms = (time.perf_counter() - t0) * 1000

        total_tok = sum(c.tokens for c in selected)
        assert len(selected) > 0
        assert total_tok <= 3000
        assert score > 0
        assert duration_ms < 150.0  # Must be fast

    def test_invalid_configurations_rejected(self):
        """Invalid configurations must raise appropriate exceptions, not fail silently."""
        optimizer = TokenOptimizer()
        with pytest.raises(KeyError):
            _ = OptimizerConfiguration["NON_EXISTENT_CONFIG_XYZ"]
