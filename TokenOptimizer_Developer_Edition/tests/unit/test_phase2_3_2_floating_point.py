"""
PINOCCHIO v2.4 — Phase 2.3.2 Floating-Point Objective Finalization Test Suite.

Adversarial Tests & Transitivity Proofs:
1. Three scores A, B, C where A ≈ B and B ≈ C but A !≈ C (demonstrates pairwise cycle under float epsilon, and proof of cycle elimination under quantization).
2. Scores immediately above and below quantization rounding boundaries (0.5e-9 boundary under scale 1e9).
3. Multiple competing subsets with near-equal total utility and different weights.
4. Input permutations to detect order-dependent results (verifying strict permutation invariance).
5. 100 randomized cases with deliberately generated near-tolerance scores compared against an independent exhaustive brute-force oracle.
"""

from __future__ import annotations

import itertools
import random
from typing import List, Tuple

import pytest

from token_optimizer.algorithms.scoring_and_knapsack import (
    FLOAT_TOLERANCE,
    SCORE_QUANTIZATION_SCALE,
    ScoreComparisonPolicy,
    ScoredChunk,
    _chunk_tier3_key,
    _is_better_knapsack_solution,
    quantize_score,
    solve_exact_01_knapsack,
)


def mk_chunk(
    chunk_id: str,
    tokens: int,
    score: float,
    content: str = "code snippet",
    file_path: str = "src/module.py",
    is_protected: bool = False,
    occurrence_id: str = "",
    line_range: Tuple[int, int] = (1, 10),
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
        line_range=line_range,
    )


# ==============================================================================
# INDEPENDENT EXHAUSTIVE BRUTE-FORCE REFERENCE ORACLE (QUANTIZED OBJECTIVE)
# ==============================================================================

def exhaustive_oracle_quantized(
    chunks: List[ScoredChunk],
    capacity: int,
    q_scale: int = SCORE_QUANTIZATION_SCALE,
) -> Tuple[int, int, List[ScoredChunk]]:
    """Independent exhaustive brute-force oracle implementing the 3-tier quantized objective:
    
    1. Maximize total integer utility sum(quantize_score(c.score, q_scale)).
    2. Minimize total token consumption sum(c.tokens).
    3. Select lexicographically smallest sequence of _chunk_tier3_key(c).
    """
    if capacity <= 0 or not chunks:
        return 0, 0, []

    valid = [c for c in chunks if c.score > 0 and c.tokens <= capacity]
    if not valid:
        return 0, 0, []

    best_q = -1
    best_weight = float("inf")
    best_combo: List[ScoredChunk] = []
    best_keys: Tuple = ()

    for r in range(len(valid) + 1):
        for combo in itertools.combinations(valid, r):
            tot_w = sum(c.tokens for c in combo)
            if tot_w <= capacity:
                tot_q = sum(quantize_score(c.score, q_scale) for c in combo)
                combo_keys = tuple(sorted(_chunk_tier3_key(c) for c in combo))

                is_better = False
                if tot_q > best_q:
                    is_better = True
                elif tot_q == best_q:
                    if tot_w < best_weight:
                        is_better = True
                    elif tot_w == best_weight:
                        if combo_keys < best_keys:
                            is_better = True

                if is_better:
                    best_q = tot_q
                    best_weight = tot_w
                    best_combo = list(combo)
                    best_keys = combo_keys

    return best_q, best_weight, best_combo


# ==============================================================================
# 1. NON-TRANSITIVITY PROOF & INTRANSITIVE CYCLE ELIMINATION
# ==============================================================================
class TestNonTransitivityAndCycleElimination:

    def test_float_tolerance_cycle_demonstration(self):
        """
        Mathematical proof of the non-transitivity vulnerability in float epsilon comparisons.
        
        Let tol = 1e-9.
        S1: score 10.0, weight 5
        S2: score 10.0 + 0.6e-9, weight 8
        S3: score 10.0 + 1.2e-9, weight 10
        
        Pairwise float comparisons:
        |S2.u - S1.u| = 0.6e-9 <= tol -> equal utility, S1 has lighter weight -> S1 beats S2.
        |S3.u - S2.u| = 0.6e-9 <= tol -> equal utility, S2 has lighter weight -> S2 beats S3.
        |S3.u - S1.u| = 1.2e-9 > tol  -> S3 has strictly higher utility       -> S3 beats S1.
        
        Cycle: S1 > S2 > S3 > S1!
        """
        tol = 1e-9
        s1_u, s1_w, s1_k = 10.0, 5, ("s1",)
        s2_u, s2_w, s2_k = 10.0 + 0.6e-9, 8, ("s2",)
        s3_u, s3_w, s3_k = 10.0 + 1.2e-9, 10, ("s3",)

        s1_beats_s2 = _is_better_knapsack_solution(s1_u, s1_w, s1_k, s2_u, s2_w, s2_k, tol)
        s2_beats_s3 = _is_better_knapsack_solution(s2_u, s2_w, s2_k, s3_u, s3_w, s3_k, tol)
        s3_beats_s1 = _is_better_knapsack_solution(s3_u, s3_w, s3_k, s1_u, s1_w, s1_k, tol)

        assert s1_beats_s2 is True, "S1 must beat S2 on weight when scores are within tolerance"
        assert s2_beats_s3 is True, "S2 must beat S3 on weight when scores are within tolerance"
        assert s3_beats_s1 is True, "S3 must beat S1 on utility when difference exceeds tolerance"
        # Proves cycle exists under floating tolerance
        assert (s1_beats_s2 and s2_beats_s3 and s3_beats_s1) is True

    def test_quantization_eliminates_cycle_and_guarantees_transitivity(self):
        """
        Under integer quantization (scale Q = 1e9):
        U(S1) = round(10.0 * 1e9) = 10_000_000_000
        U(S2) = round((10.0 + 0.6e-9) * 1e9) = 10_000_000_001
        U(S3) = round((10.0 + 1.2e-9) * 1e9) = 10_000_000_001
        
        Now:
        - S2 and S3 map to the exact same integer bin (10_000_000_001).
          Tier 2 weight decides: S2 (weight 8) beats S3 (weight 10) -> S2 beats S3.
        - S2 has strictly higher integer utility than S1 (10_000_000_001 > 10_000_000_000) -> S2 beats S1.
        - S3 has strictly higher integer utility than S1 (10_000_000_001 > 10_000_000_000) -> S3 beats S1.
        
        Resulting order: S2 > S3 > S1.
        Transitivity holds: S2 > S3 and S3 > S1 implies S2 > S1. Zero cycles!
        """
        c1 = mk_chunk("s1", 5, 10.0, occurrence_id="occ_1")
        c2 = mk_chunk("s2", 8, 10.0 + 0.6e-9, occurrence_id="occ_2")
        c3 = mk_chunk("s3", 10, 10.0 + 1.2e-9, occurrence_id="occ_3")

        # Capacity 10 (can only select 1 of the three)
        sel, drop, val = solve_exact_01_knapsack([c1, c2, c3], capacity=10, quantization_scale=SCORE_QUANTIZATION_SCALE)

        assert len(sel) == 1
        assert sel[0].chunk_id == "s2", f"S2 must be globally optimal under transitive objective, got {sel[0].chunk_id}"
        assert sel[0].tokens == 8


# ==============================================================================
# 2. SCORES IMMEDIATELY ABOVE AND BELOW ROUNDING BOUNDARIES
# ==============================================================================
class TestRoundingBoundaryAdversarialCases:

    def test_scores_immediately_below_rounding_boundary(self):
        """
        Scale Q = 1e9. Rounding threshold between bin K and K+1 is at K + 0.5e-9.
        Offset = +0.4e-9 is immediately BELOW the boundary.
        round((10.0 + 0.4e-9) * 1e9) rounds to 10_000_000_000 (same bin as 10.0).
        
        Because quantized utilities are equal, Tier 2 weight tie-breaking MUST select the lighter chunk.
        """
        c_heavy = mk_chunk("heavy", 8, 10.0 + 0.4e-9, occurrence_id="occ_h")
        c_light = mk_chunk("light", 4, 10.0, occurrence_id="occ_l")

        sel, drop, val = solve_exact_01_knapsack([c_heavy, c_light], capacity=10, quantization_scale=SCORE_QUANTIZATION_SCALE)
        assert len(sel) == 1
        assert sel[0].chunk_id == "light"
        assert sel[0].tokens == 4

    def test_scores_immediately_above_rounding_boundary(self):
        """
        Offset = +0.6e-9 is immediately ABOVE the boundary.
        round((10.0 + 0.6e-9) * 1e9) rounds UP to 10_000_000_001.
        
        Because quantized utility is strictly higher (10_000_000_001 > 10_000_000_000),
        Tier 1 utility MUST select the chunk with higher score despite heavier weight.
        """
        c_heavy = mk_chunk("heavy", 8, 10.0 + 0.6e-9, occurrence_id="occ_h")
        c_light = mk_chunk("light", 4, 10.0, occurrence_id="occ_l")

        sel, drop, val = solve_exact_01_knapsack([c_heavy, c_light], capacity=10, quantization_scale=SCORE_QUANTIZATION_SCALE)
        assert len(sel) == 1
        assert sel[0].chunk_id == "heavy"
        assert sel[0].tokens == 8


# ==============================================================================
# 3. COMPETING SUBSETS WITH NEAR-EQUAL TOTAL UTILITY AND DIFFERENT WEIGHTS
# ==============================================================================
class TestCompetingSubsetsNearEqualUtility:

    def test_multi_item_subsets_competing_at_near_equal_utility(self):
        """
        Capacity = 30.
        Subset 1: {c1a, c1b} -> weight = 15 + 15 = 30, scores = 10.0 + 10.0 = 20.0
        Subset 2: {c2a, c2b} -> weight = 10 + 10 = 20, scores = 10.0 + (10.0 + 0.2e-9) = 20.0 + 0.2e-9
        
        Both subsets round to quantized total utility = 20_000_000_000.
        Tier 2 weight MUST prefer Subset 2 (20 tokens < 30 tokens).
        """
        c1a = mk_chunk("c1a", 15, 10.0, occurrence_id="occ_1a")
        c1b = mk_chunk("c1b", 15, 10.0, occurrence_id="occ_1b")
        c2a = mk_chunk("c2a", 10, 10.0, occurrence_id="occ_2a")
        c2b = mk_chunk("c2b", 10, 10.0 + 0.2e-9, occurrence_id="occ_2b")

        sel, drop, val = solve_exact_01_knapsack(
            [c1a, c1b, c2a, c2b], capacity=30, quantization_scale=SCORE_QUANTIZATION_SCALE
        )
        sel_ids = {c.chunk_id for c in sel}
        assert sel_ids == {"c2a", "c2b"}
        assert sum(c.tokens for c in sel) == 20


# ==============================================================================
# 4. INPUT PERMUTATION INVARIANCE TESTS
# ==============================================================================
class TestInputPermutationInvariance:

    def test_all_permutations_yield_identical_selection(self):
        """Tests that permutations of input items produce 100% identical logical selection."""
        rng = random.Random(777)
        base_items = [
            mk_chunk("item_a", 10, 20.0, occurrence_id="occ_a"),
            mk_chunk("item_b", 15, 20.0 + 0.1e-9, occurrence_id="occ_b"),
            mk_chunk("item_c", 8, 15.0, occurrence_id="occ_c"),
            mk_chunk("item_d", 12, 18.0, occurrence_id="occ_d"),
            mk_chunk("item_e", 20, 35.0, occurrence_id="occ_e"),
        ]

        # Baseline run
        ref_sel, _, ref_val = solve_exact_01_knapsack(
            base_items, capacity=35, quantization_scale=SCORE_QUANTIZATION_SCALE
        )
        ref_keys = sorted(_chunk_tier3_key(c) for c in ref_sel)

        # Test 25 distinct random permutations
        for perm_idx in range(25):
            shuffled = list(base_items)
            rng.shuffle(shuffled)
            test_sel, _, test_val = solve_exact_01_knapsack(
                shuffled, capacity=35, quantization_scale=SCORE_QUANTIZATION_SCALE
            )
            test_keys = sorted(_chunk_tier3_key(c) for c in test_sel)

            assert test_keys == ref_keys, f"Permutation {perm_idx} produced different selection!"
            assert test_val == ref_val, f"Permutation {perm_idx} produced different value!"


# ==============================================================================
# 5. 100 RANDOMIZED CASES WITH ADVERSARIAL NEAR-TOLERANCE SCORES
# ==============================================================================
class TestRandomizedNearToleranceAgainstExhaustiveOracle:

    def test_100_adversarial_near_tolerance_datasets_against_oracle(self):
        """
        Generates 100 datasets with scores deliberately chosen near tolerance/quantization boundaries:
        offsets in {0, +-0.499e-9, +-0.501e-9, +-1.0e-9, +-1.5e-9}.
        Compares production DP against exhaustive reference oracle implementing the exact same objective.
        """
        rng = random.Random(4242)
        boundary_offsets = [
            0.0,
            0.499e-9,
            -0.499e-9,
            0.501e-9,
            -0.501e-9,
            1.0e-9,
            -1.0e-9,
            1.5e-9,
            -1.5e-9,
        ]

        for case_idx in range(100):
            n_items = rng.randint(4, 8)
            capacity = rng.randint(20, 60)

            items = []
            for i in range(n_items):
                base_score = round(rng.uniform(5.0, 30.0), 4)
                offset = rng.choice(boundary_offsets)
                score = max(0.01, base_score + offset)
                tokens = rng.randint(5, 25)
                cid = f"chunk_{rng.randint(1, 3)}"
                items.append(mk_chunk(cid, tokens, score, occurrence_id=f"occ_{i:03d}"))

            # Run production DP solver
            prod_sel, prod_drop, _ = solve_exact_01_knapsack(
                items, capacity, quantization_scale=SCORE_QUANTIZATION_SCALE
            )
            prod_q = sum(quantize_score(c.score, SCORE_QUANTIZATION_SCALE) for c in prod_sel)
            prod_w = sum(c.tokens for c in prod_sel)
            prod_keys = sorted(_chunk_tier3_key(c) for c in prod_sel)

            # Run exhaustive oracle
            ora_q, ora_w, ora_sel = exhaustive_oracle_quantized(
                items, capacity, q_scale=SCORE_QUANTIZATION_SCALE
            )
            ora_keys = sorted(_chunk_tier3_key(c) for c in ora_sel)

            # Assert complete agreement
            assert prod_q == ora_q, (
                f"Case {case_idx}: Quantized score mismatch. Prod={prod_q}, Oracle={ora_q}"
            )
            assert prod_w == ora_w, (
                f"Case {case_idx}: Weight mismatch. Prod={prod_w}, Oracle={ora_w}"
            )
            assert prod_keys == ora_keys, (
                f"Case {case_idx}: Selection mismatch.\nProd:   {prod_keys}\nOracle: {ora_keys}"
            )
            assert len(prod_sel) + len(prod_drop) == len(items), (
                f"Case {case_idx}: Dropped item accounting mismatch."
            )
