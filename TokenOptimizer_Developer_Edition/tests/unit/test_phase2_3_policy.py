"""
Phase 2.3 Optimization Policy, Floating-Point Tolerance, and Performance Tests.

Covers:
1. Adaptive algorithm selection policy:
   - EXACT global optimum disclosure
   - Resource limit enforcement (NO silent fallback)
   - Controlled approximation disclosure (is_approximated=True, HEURISTIC_NO_GUARANTEE)
2. Universal floating-point tolerance (FLOAT_TOLERANCE = 1e-9):
   - Boundary test above tolerance (1e-8): strictly unequal, score wins
   - Boundary test below tolerance (1e-10): equal utility, lighter weight wins
3. Stable occurrence identity generation during ingestion.
"""

import pytest
from token_optimizer.algorithms.scoring_and_knapsack import (
    ScoredChunk,
    solve_exact_01_knapsack,
    solve_knapsack_with_protected_set,
    ensure_stable_occurrence_identities,
    FLOAT_TOLERANCE,
    OptimizationPolicy,
    OptimizationMetadata,
    SolverAlgorithm,
    OptimalityGuarantee,
    ResourceLimitStatus,
    ResourceLimitExceededException,
)


def mk_chunk(
    chunk_id: str,
    tokens: int,
    score: float,
    content: str = "code",
    file_path: str = "src/main.py",
    is_protected: bool = False,
    occurrence_id: str = "",
) -> ScoredChunk:
    return ScoredChunk(
        chunk_id=chunk_id,
        content=content,
        tokens=tokens,
        category="code",
        is_protected=is_protected,
        score=score,
        file_path=file_path,
        occurrence_id=occurrence_id,
    )


# ==============================================================================
# 1. OPTIMIZATION POLICY & DISCLOSURE TESTS
# ==============================================================================
class TestOptimizationPolicyAndDisclosure:

    def test_exact_mode_within_limits_discloses_global_optimum(self):
        c1 = mk_chunk("c1", 10, 50.0)
        c2 = mk_chunk("c2", 20, 80.0)

        res = solve_knapsack_with_protected_set([c1, c2], net_budget=30, solver_mode="exact")
        meta: OptimizationMetadata = res.metadata

        assert meta is not None
        assert meta.algorithm_used == SolverAlgorithm.EXACT_DP
        assert meta.optimality_guarantee == OptimalityGuarantee.GLOBAL_OPTIMUM
        assert meta.resource_limit_status == ResourceLimitStatus.WITHIN_LIMITS
        assert meta.is_approximated is False
        assert "within safety limits" in meta.selection_reason.lower()

    def test_search_space_exceeded_strict_no_silent_fallback(self):
        """When N*C exceeds threshold and allow_approximation=False, raises ResourceLimitExceededException."""
        chunks = [mk_chunk(f"c_{i}", 50, 100.0) for i in range(20)]
        policy = OptimizationPolicy(
            solver_mode="exact",
            allow_approximation=False,
            max_exact_search_space=500,  # 20 * 1000 = 20,000 > 500
        )

        with pytest.raises(ResourceLimitExceededException, match="RESOURCE LIMIT EXCEEDED"):
            solve_knapsack_with_protected_set(chunks, net_budget=1000, policy=policy)

    def test_search_space_exceeded_with_permitted_approximation(self):
        """When N*C exceeds threshold and allow_approximation=True, switches to greedy with full disclosure."""
        chunks = [mk_chunk(f"c_{i}", 50, 100.0) for i in range(20)]
        policy = OptimizationPolicy(
            solver_mode="exact",
            allow_approximation=True,
            max_exact_search_space=500,
        )

        res = solve_knapsack_with_protected_set(chunks, net_budget=1000, policy=policy)
        meta: OptimizationMetadata = res.metadata

        assert meta.algorithm_used == SolverAlgorithm.GREEDY_DENSITY
        assert meta.optimality_guarantee == OptimalityGuarantee.HEURISTIC_NO_GUARANTEE
        assert meta.resource_limit_status == ResourceLimitStatus.EXCEEDED_APPROXIMATION_PERMITTED
        assert meta.is_approximated is True
        assert "approximation explicitly permitted" in meta.selection_reason.lower()

    def test_explicit_greedy_solver_mode_disclosure(self):
        c1 = mk_chunk("c1", 10, 50.0)
        res = solve_knapsack_with_protected_set([c1], net_budget=20, solver_mode="greedy")
        meta: OptimizationMetadata = res.metadata

        assert meta.algorithm_used == SolverAlgorithm.GREEDY_DENSITY
        assert meta.optimality_guarantee == OptimalityGuarantee.HEURISTIC_NO_GUARANTEE
        assert meta.is_approximated is True
        assert "explicitly requested" in meta.selection_reason.lower()


# ==============================================================================
# 2. FLOATING-POINT COMPARISON TOLERANCE BOUNDARY TESTS
# ==============================================================================
class TestFloatingPointToleranceBoundaries:

    def test_score_difference_above_tolerance_strictly_unequal(self):
        """
        Score difference = 1e-8 (> FLOAT_TOLERANCE 1e-9).
        The chunk with higher score MUST be selected, even if it has higher token cost.
        """
        # Capacity = 10 (can only take 1)
        # c_higher: score 50.00000001, tokens 8
        # c_lower:  score 50.00000000, tokens 4
        # diff = 1e-8 > 1e-9 -> strictly higher utility!
        c_higher = mk_chunk("higher", 8, 50.0 + 1e-8)
        c_lower = mk_chunk("lower", 4, 50.0)

        sel, dropped, u = solve_exact_01_knapsack([c_higher, c_lower], 10, tol=FLOAT_TOLERANCE)
        assert len(sel) == 1
        assert sel[0].chunk_id == "higher"
        assert sel[0].tokens == 8

    def test_score_difference_below_tolerance_treated_as_equal_utility(self):
        """
        Score difference = 1e-10 (<= FLOAT_TOLERANCE 1e-9).
        Scores are treated as EQUAL utility. Tier 2 (weight) MUST select the lighter chunk.
        """
        # Capacity = 10 (can only take 1)
        # c_heavy: score 50.0000000001, tokens 8
        # c_light: score 50.0000000000, tokens 4
        # diff = 1e-10 <= 1e-9 -> treated as equal utility!
        c_heavy = mk_chunk("heavy", 8, 50.0 + 1e-10)
        c_light = mk_chunk("light", 4, 50.0)

        sel, dropped, u = solve_exact_01_knapsack([c_heavy, c_light], 10, tol=FLOAT_TOLERANCE)
        assert len(sel) == 1
        assert sel[0].chunk_id == "light"
        assert sel[0].tokens == 4


# ==============================================================================
# 3. STABLE OCCURRENCE IDENTITY INGESTION TESTS
# ==============================================================================
class TestStableOccurrenceIngestion:

    def test_ingestion_assigns_sequential_occurrence_ids_to_identical_twins(self):
        """When two chunk instances share identical attributes and no occurrence_id, assigns occ_000 and occ_001."""
        c1 = mk_chunk("dup", 10, 50.0, content="same code", occurrence_id="")
        c2 = mk_chunk("dup", 10, 50.0, content="same code", occurrence_id="")

        ensure_stable_occurrence_identities([c1, c2])

        assert c1.occurrence_id == "occ_000"
        assert c2.occurrence_id == "occ_001"

    def test_accounting_complete_with_identical_twins(self):
        """Both identical twins are accounted for across selected and dropped."""
        c1 = mk_chunk("twin", 5, 20.0, content="exact same", occurrence_id="")
        c2 = mk_chunk("twin", 5, 20.0, content="exact same", occurrence_id="")

        # Capacity fits only 1
        sel, dropped, u = solve_exact_01_knapsack([c1, c2], 5)
        assert len(sel) == 1
        assert len(dropped) == 1
        assert len(sel) + len(dropped) == 2
        assert sel[0].occurrence_id == "occ_000"
        assert dropped[0].occurrence_id == "occ_001"
