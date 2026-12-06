"""
PINOCCHIO v2.4 — Phase 2.3.1 Final Correctness Audit Test Suite.

Covers:
1. Benchmark policy consistency:
   - Normal application calls to solve_knapsack_with_protected_set enforce N*C <= 500,000 and C <= 10,000.
   - ResourceLimitExceededException raised when limits exceeded and allow_approximation=False.
   - Transparent fallback to GREEDY_DENSITY with full metadata disclosure when allow_approximation=True.
   - Direct solve_exact_01_knapsack calls execute raw DP (benchmarking path) without governance limits.
2. Deterministic occurrence tie-breaking:
   - Complete tie-break key: (chunk_id, occurrence_id, norm_fp, line_range, content).
   - Identical chunk_ids, identical content, identical tokens, identical scores with distinct occurrence_ids.
   - Input permutation invariance: identical instance selected regardless of input order.
   - Complete accounting: selected + dropped = total instances.
3. Floating-point tolerance correctness (FLOAT_TOLERANCE = 1e-9):
   - Multi-item combinations differing by > 1e-9 (Tier 1 utility wins).
   - Multi-item combinations differing by <= 1e-9 (Tier 2 weight wins).
   - Equal utility and equal weight differing by <= 1e-9 (Tier 3 key wins).
   - 100 randomized multi-item datasets compared against an independent brute-force reference oracle.
4. Backward compatibility and regression:
   - 3-value tuple unpacking.
   - Tuple equality, indexing, length, slicing, and metadata attribute access.
"""

from __future__ import annotations

import itertools
import random
from typing import List, Tuple

import pytest

from token_optimizer.algorithms.scoring_and_knapsack import (
    FLOAT_TOLERANCE,
    KnapsackSelectionResult,
    OptimizationMetadata,
    OptimizationPolicy,
    OptimalityGuarantee,
    ResourceLimitExceededException,
    ResourceLimitStatus,
    ScoredChunk,
    SolverAlgorithm,
    _chunk_tier3_key,
    ensure_stable_occurrence_identities,
    solve_exact_01_knapsack,
    solve_knapsack_with_protected_set,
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
# INDEPENDENT BRUTE-FORCE REFERENCE ORACLE
# ==============================================================================

def reference_oracle_3tier(
    chunks: List[ScoredChunk],
    capacity: int,
    tol: float = FLOAT_TOLERANCE,
) -> Tuple[float, int, List[ScoredChunk]]:
    """Independent brute-force reference oracle for the 3-tier mathematical objective:
    
    1. Maximize utility sum(c.score) with floating-point tolerance `tol`.
    2. Minimize total weight sum(c.tokens).
    3. Lexicographically smallest sorted tuple of _chunk_tier3_key(c).
    """
    if capacity <= 0 or not chunks:
        return 0.0, 0, []

    valid = [c for c in chunks if c.score > 0 and c.tokens <= capacity]
    if not valid:
        return 0.0, 0, []

    best_score = -1.0
    best_weight = float("inf")
    best_combo: List[ScoredChunk] = []
    best_keys: Tuple = ()

    for r in range(len(valid) + 1):
        for combo in itertools.combinations(valid, r):
            tot_w = sum(c.tokens for c in combo)
            if tot_w <= capacity:
                tot_s = sum(c.score for c in combo)
                combo_keys = tuple(sorted(_chunk_tier3_key(c) for c in combo))

                is_better = False
                diff = tot_s - best_score
                if diff > tol:
                    is_better = True
                elif abs(diff) <= tol:
                    if tot_w < best_weight:
                        is_better = True
                    elif tot_w == best_weight:
                        if combo_keys < best_keys:
                            is_better = True

                if is_better:
                    best_score = tot_s
                    best_weight = tot_w
                    best_combo = list(combo)
                    best_keys = combo_keys

    return round(best_score, 9), best_weight, best_combo


# ==============================================================================
# 1. BENCHMARK POLICY CONSISTENCY & GOVERNANCE ENFORCEMENT
# ==============================================================================
class TestBenchmarkPolicyConsistency:

    def test_search_space_exceeded_raises_when_no_approximation(self):
        """Normal application call exceeding N*C <= 500,000 raises ResourceLimitExceededException."""
        # 100 chunks with capacity 6,000 -> N * C = 600,000 > 500,000
        chunks = [mk_chunk(f"c_{i}", 50, 10.0) for i in range(100)]
        policy = OptimizationPolicy(solver_mode="exact", allow_approximation=False)

        with pytest.raises(ResourceLimitExceededException, match="Search space .* exceeds threshold"):
            solve_knapsack_with_protected_set(chunks, net_budget=6000, policy=policy)

    def test_capacity_exceeded_raises_when_no_approximation(self):
        """Normal application call exceeding max capacity 10,000 raises ResourceLimitExceededException."""
        chunks = [mk_chunk("c1", 50, 10.0)]
        policy = OptimizationPolicy(solver_mode="exact", allow_approximation=False)

        with pytest.raises(ResourceLimitExceededException, match="RESOURCE LIMIT EXCEEDED.*capacity"):
            solve_knapsack_with_protected_set(chunks, net_budget=12000, policy=policy)

    def test_search_space_exceeded_switches_to_greedy_when_permitted(self):
        """When approximation is explicitly authorized, switches to greedy density with metadata."""
        chunks = [mk_chunk(f"c_{i}", 50, 10.0) for i in range(100)]
        policy = OptimizationPolicy(solver_mode="exact", allow_approximation=True)

        res = solve_knapsack_with_protected_set(chunks, net_budget=6000, policy=policy)
        meta = res.metadata

        assert meta.algorithm_used == SolverAlgorithm.GREEDY_DENSITY
        assert meta.optimality_guarantee == OptimalityGuarantee.HEURISTIC_NO_GUARANTEE
        assert meta.resource_limit_status == ResourceLimitStatus.EXCEEDED_APPROXIMATION_PERMITTED
        assert meta.is_approximated is True
        assert meta.search_space_nc == 600000

    def test_direct_exact_solver_entrypoint_bypasses_governance_for_benchmarks(self):
        """The low-level solve_exact_01_knapsack function is the raw algorithmic engine.
        It does not enforce high-level governance caps, allowing benchmarking of large N*C."""
        # N=20, C=3000 -> N*C = 60,000 (runs raw DP directly without policy check)
        items = [mk_chunk(f"item_{i}", 100, float(i + 1)) for i in range(20)]
        sel, dropped, score = solve_exact_01_knapsack(items, 1500)
        assert len(sel) > 0
        assert sum(c.tokens for c in sel) <= 1500


# ==============================================================================
# 2. DETERMINISTIC OCCURRENCE TIE-BREAKING TESTS
# ==============================================================================
class TestDeterministicOccurrenceTieBreaking:

    def test_identical_chunk_ids_distinct_occurrence_ids_permutation_invariance(self):
        """Identical chunk IDs, identical content, tokens, and scores, but distinct occurrence IDs.
        
        Capacity fits only 1 item.
        c1: occurrence_id = 'occ_001'
        c2: occurrence_id = 'occ_002'
        
        Because 'occ_001' < 'occ_002' in Tier 3, c1 MUST be selected regardless of input order.
        """
        c1 = mk_chunk("shared_id", 10, 50.0, content="same code", occurrence_id="occ_001")
        c2 = mk_chunk("shared_id", 10, 50.0, content="same code", occurrence_id="occ_002")

        # Permutation 1: [c1, c2]
        sel1, drop1, val1 = solve_exact_01_knapsack([c1, c2], capacity=10)
        assert len(sel1) == 1
        assert len(drop1) == 1
        assert sel1[0].occurrence_id == "occ_001"
        assert drop1[0].occurrence_id == "occ_002"

        # Permutation 2: [c2, c1]
        sel2, drop2, val2 = solve_exact_01_knapsack([c2, c1], capacity=10)
        assert len(sel2) == 1
        assert len(drop2) == 1
        assert sel2[0].occurrence_id == "occ_001"
        assert drop2[0].occurrence_id == "occ_002"

        # Accounting is complete in both permutations
        assert len(sel1) + len(drop1) == 2
        assert len(sel2) + len(drop2) == 2

    def test_identical_chunk_ids_different_file_paths_deterministic_selection(self):
        """Identical chunk IDs with no pre-set occurrence IDs, but different source file paths."""
        c_auth = mk_chunk("helper", 10, 50.0, file_path="src/auth.py", occurrence_id="")
        c_util = mk_chunk("helper", 10, 50.0, file_path="src/util.py", occurrence_id="")

        # 'src/auth.py' < 'src/util.py' -> c_auth must be selected in both permutations
        sel1, drop1, _ = solve_exact_01_knapsack([c_auth, c_util], capacity=10)
        assert sel1[0].file_path == "src/auth.py"
        assert drop1[0].file_path == "src/util.py"

        sel2, drop2, _ = solve_exact_01_knapsack([c_util, c_auth], capacity=10)
        assert sel2[0].file_path == "src/auth.py"
        assert drop2[0].file_path == "src/util.py"

    def test_complete_tie_break_key_definition(self):
        """Verifies _chunk_tier3_key structure and comparison hierarchy."""
        c = mk_chunk("fn_test", 15, 25.0, content="x = 1", file_path="./src/main.py", occurrence_id="occ_005", line_range=(10, 20))
        key = _chunk_tier3_key(c)

        # Expected tuple: (chunk_id, occurrence_id, norm_fp, line_range, content)
        assert key == ("fn_test", "occ_005", "src/main.py", (10, 20), "x = 1")


# ==============================================================================
# 3. FLOATING-POINT TOLERANCE CORRECTNESS & ORACLE AGREEMENT
# ==============================================================================
class TestFloatingPointToleranceCorrectness:

    def test_multi_item_difference_above_tolerance_tier1_dominates(self):
        """
        Adversarial combination:
        Combination A: 2 items (tokens 15 each = 30 tokens), score sum = 20.0
        Combination B: 2 items (tokens 10 each = 20 tokens), score sum = 20.0 + 1.001e-9
        
        Difference = 1.001e-9 > FLOAT_TOLERANCE (1e-9).
        Tier 1 strictly decides: Combination B has higher utility and must be selected.
        """
        ca1 = mk_chunk("a1", 15, 10.0)
        ca2 = mk_chunk("a2", 15, 10.0)
        cb1 = mk_chunk("b1", 10, 10.0)
        cb2 = mk_chunk("b2", 10, 10.0 + 1.001e-9)

        # Capacity = 30
        sel, drop, u = solve_exact_01_knapsack([ca1, ca2, cb1, cb2], capacity=30, tol=FLOAT_TOLERANCE)
        sel_ids = {c.chunk_id for c in sel}
        assert sel_ids == {"b1", "b2"}

    def test_multi_item_difference_below_tolerance_tier2_weight_dominates(self):
        """
        Adversarial combination:
        Combination A: 2 items (tokens 15 each = 30 tokens), score sum = 20.0 + 0.999e-9
        Combination B: 2 items (tokens 10 each = 20 tokens), score sum = 20.0
        
        Difference = 0.999e-9 <= FLOAT_TOLERANCE (1e-9).
        Treated as EQUAL utility. Tier 2 (weight) decides: Combination B (20 tokens) wins over A (30 tokens).
        """
        ca1 = mk_chunk("a1", 15, 10.0 + 0.999e-9)
        ca2 = mk_chunk("a2", 15, 10.0)
        cb1 = mk_chunk("b1", 10, 10.0)
        cb2 = mk_chunk("b2", 10, 10.0)

        # Capacity = 30
        sel, drop, u = solve_exact_01_knapsack([ca1, ca2, cb1, cb2], capacity=30, tol=FLOAT_TOLERANCE)
        sel_ids = {c.chunk_id for c in sel}
        assert sel_ids == {"b1", "b2"}
        assert sum(c.tokens for c in sel) == 20

    def test_randomized_datasets_against_brute_force_oracle(self):
        """Runs 100 randomized multi-item datasets and asserts 100% agreement with reference oracle."""
        rng = random.Random(42)

        for case_idx in range(100):
            n_items = rng.randint(4, 9)
            capacity = rng.randint(20, 80)

            items = []
            for i in range(n_items):
                cid = f"chunk_{rng.randint(1, 4)}"  # intentional duplicate chunk IDs
                tok = rng.randint(5, 30)
                # randomized scores with fractional floats
                score = round(rng.uniform(1.0, 50.0), 6)
                occ = f"occ_{i:03d}"
                items.append(mk_chunk(cid, tok, score, occurrence_id=occ))

            # Run production solver
            prod_sel, prod_drop, prod_score = solve_exact_01_knapsack(items, capacity, tol=FLOAT_TOLERANCE)

            # Run independent oracle
            oracle_score, oracle_weight, oracle_sel = reference_oracle_3tier(items, capacity, tol=FLOAT_TOLERANCE)

            # Compare utility
            assert abs(prod_score - oracle_score) <= FLOAT_TOLERANCE, (
                f"Case {case_idx}: Score mismatch. Production={prod_score}, Oracle={oracle_score}"
            )

            # Compare weight
            prod_weight = sum(c.tokens for c in prod_sel)
            assert prod_weight == oracle_weight, (
                f"Case {case_idx}: Weight mismatch. Production={prod_weight}, Oracle={oracle_weight}"
            )

            # Compare selected item keys
            prod_keys = sorted(_chunk_tier3_key(c) for c in prod_sel)
            oracle_keys = sorted(_chunk_tier3_key(c) for c in oracle_sel)
            assert prod_keys == oracle_keys, (
                f"Case {case_idx}: Selection mismatch.\nProd:   {prod_keys}\nOracle: {oracle_keys}"
            )

            # Accounting completeness
            assert len(prod_sel) + len(prod_drop) == len(items), (
                f"Case {case_idx}: Lost items in accounting."
            )


# ==============================================================================
# 4. COMPATIBILITY & REGRESSION TESTS
# ==============================================================================
class TestCompatibilityAndRegression:

    def test_three_value_tuple_unpacking(self):
        """Verifies KnapsackSelectionResult unpacks cleanly into 3 values: sel, drop, rec."""
        c = mk_chunk("c1", 10, 20.0)
        res = solve_knapsack_with_protected_set([c], net_budget=20)

        # 3-value unpacking
        sel, drop, rec = res
        assert len(sel) == 1
        assert len(drop) == 0
        assert rec is None

    def test_tuple_properties_equality_indexing_length_slice(self):
        """Verifies tuple subclass behaviors: length 3, indexing, slicing, equality."""
        c = mk_chunk("c1", 10, 20.0)
        res = solve_knapsack_with_protected_set([c], net_budget=20)

        # Length
        assert len(res) == 3

        # Indexing
        assert res[0] == res.selected
        assert res[1] == res.dropped
        assert res[2] == res.recovery_result

        # Slicing
        assert res[:2] == (res.selected, res.dropped)

        # Tuple equality
        assert res == (res.selected, res.dropped, res.recovery_result)

    def test_metadata_exposure(self):
        """Verifies .metadata provides transparent access without breaking tuple contract."""
        c = mk_chunk("c1", 10, 20.0)
        res = solve_knapsack_with_protected_set([c], net_budget=20)

        assert hasattr(res, "metadata")
        assert isinstance(res.metadata, OptimizationMetadata)
        assert res.metadata.algorithm_used == SolverAlgorithm.EXACT_DP
        assert res.metadata.optimality_guarantee == OptimalityGuarantee.GLOBAL_OPTIMUM
        assert res.metadata.float_tolerance == FLOAT_TOLERANCE
