"""
Phase 2.2 Final Edge-Case Verification Test Suite for PINOCCHIO v2.4.

Covers:
1. Stable chunk identity with composite identities (file_path, line_range, occurrence_id, protection).
2. Expanded oracle edge cases (zero scores, negative scores, fractional scores, near-equal floats, exact budget fit, zero budget).
3. Protected evidence safety (never silently dropped, conflict handling, duplicate ID collision safety, complete instance accounting).
"""

import itertools
import pytest
from typing import List, Tuple

from token_optimizer.algorithms.scoring_and_knapsack import (
    ScoredChunk,
    solve_exact_01_knapsack,
    solve_knapsack_with_protected_set,
    BudgetConflictException,
    OptimizationStatus,
    RecoveryAction,
)


def mk_edge_chunk(
    chunk_id: str,
    tokens: int,
    score: float,
    content: str = "content",
    category: str = "code",
    is_protected: bool = False,
    file_path: str = "src/main.py",
    line_range: Tuple[int, int] = (1, 10),
    occurrence_id: str = "",
) -> ScoredChunk:
    c = ScoredChunk(
        chunk_id=chunk_id,
        content=content,
        tokens=tokens,
        category=category,
        is_protected=is_protected,
        score=score,
        file_path=file_path,
        line_range=line_range,
        occurrence_id=occurrence_id,
    )
    if tokens > 0:
        c.density = score / tokens
    return c


def brute_force_edge_oracle(
    chunks: List[ScoredChunk],
    capacity: int,
) -> Tuple[float, int, List[str]]:
    """Independent oracle for edge cases including negative/zero scores and fractional floats."""
    if capacity <= 0 or not chunks:
        return 0.0, 0, []

    # Filter items that can realistically be chosen (score > 0 and weight <= capacity)
    # Any subset with items score <= 0 is strictly worse than the same subset without them
    valid = [c for c in chunks if c.score > 0 and c.tokens <= capacity]
    best_u = -1.0
    best_w = float("inf")
    best_ids = []

    for r in range(len(valid) + 1):
        for combo in itertools.combinations(valid, r):
            tot_w = sum(c.tokens for c in combo)
            if tot_w <= capacity:
                tot_u = round(sum(c.score for c in combo), 8)
                sorted_ids = sorted(c.chunk_id for c in combo)

                is_better = False
                if tot_u > best_u + 1e-9:
                    is_better = True
                elif abs(tot_u - best_u) <= 1e-9:
                    if tot_w < best_w:
                        is_better = True
                    elif tot_w == best_w:
                        if sorted_ids < best_ids:
                            is_better = True

                if is_better:
                    best_u = tot_u
                    best_w = tot_w
                    best_ids = sorted_ids

    if best_u < 0:
        return 0.0, 0, []
    return best_u, best_w, best_ids


# ==============================================================================
# 1. STABLE CHUNK IDENTITY & COMPOSITE IDENTITIES
# ==============================================================================
class TestStableChunkIdentityComposite:

    def test_duplicate_chunk_ids_different_source_file_paths(self):
        """Chunks with duplicate IDs, identical content and scores, but different file paths."""
        c_a = mk_edge_chunk("fn_dup", 10, 50.0, file_path="src/service_a.py")
        c_b = mk_edge_chunk("fn_dup", 10, 50.0, file_path="src/service_b.py")

        # Capacity fits only 1
        sel, dropped, u = solve_exact_01_knapsack([c_a, c_b], 10)
        assert len(sel) == 1
        assert len(dropped) == 1
        # src/service_a.py sorts before src/service_b.py
        assert sel[0].file_path == "src/service_a.py"
        assert dropped[0].file_path == "src/service_b.py"

    def test_identical_metadata_different_line_ranges(self):
        """Chunks with duplicate IDs and identical file paths, distinguished by line range."""
        c1 = mk_edge_chunk("block", 8, 40.0, file_path="src/app.py", line_range=(1, 20))
        c2 = mk_edge_chunk("block", 8, 40.0, file_path="src/app.py", line_range=(50, 70))

        sel, dropped, u = solve_exact_01_knapsack([c1, c2], 8)
        assert len(sel) == 1
        assert sel[0].line_range == (1, 20)
        assert dropped[0].line_range == (50, 70)

    def test_persistent_occurrence_id_tie_break(self):
        """Chunks identical in all attributes distinguished deterministically by occurrence_id."""
        c_occ2 = mk_edge_chunk("same", 5, 20.0, occurrence_id="occ_002")
        c_occ1 = mk_edge_chunk("same", 5, 20.0, occurrence_id="occ_001")

        sel, dropped, u = solve_exact_01_knapsack([c_occ2, c_occ1], 5)
        assert len(sel) == 1
        assert sel[0].occurrence_id == "occ_001"

    def test_complete_instance_accounting_under_heavy_duplicates(self):
        """10 chunks with duplicate IDs across multiple files — zero lost instances."""
        chunks = []
        for i in range(10):
            chunks.append(mk_edge_chunk(
                chunk_id="shared_chunk",
                tokens=4,
                score=10.0 + (i % 3),
                file_path=f"file_{i % 3}.py",
                line_range=(i * 10, (i + 1) * 10),
                occurrence_id=f"inst_{i:02d}",
            ))

        capacity = 16  # Fits exactly 4 chunks
        sel, dropped, u = solve_exact_01_knapsack(chunks, capacity)
        assert len(sel) == 4
        assert len(dropped) == 6
        assert len(sel) + len(dropped) == len(chunks)
        assert sum(c.tokens for c in sel) == 16


# ==============================================================================
# 2. EXPANDED ORACLE EDGE CASES
# ==============================================================================
class TestExpandedOracleEdgeCases:

    def test_zero_scores_never_selected(self):
        """Chunks with score 0.0 consume tokens without utility and must be dropped."""
        c_val = mk_edge_chunk("c_val", 10, 50.0)
        c_zero = mk_edge_chunk("c_zero", 5, 0.0)

        sel, dropped, u = solve_exact_01_knapsack([c_val, c_zero], 20)
        assert len(sel) == 1
        assert sel[0].chunk_id == "c_val"
        assert c_zero in dropped

        oracle_u, oracle_w, oracle_ids = brute_force_edge_oracle([c_val, c_zero], 20)
        assert u == oracle_u
        assert sum(c.tokens for c in sel) == oracle_w
        assert [c.chunk_id for c in sel] == oracle_ids

    def test_negative_scores_never_selected(self):
        """Chunks with negative score reduce total utility and must be dropped."""
        c1 = mk_edge_chunk("c1", 8, 30.0)
        c_neg = mk_edge_chunk("c_neg", 4, -10.0)

        sel, dropped, u = solve_exact_01_knapsack([c1, c_neg], 15)
        assert len(sel) == 1
        assert sel[0].chunk_id == "c1"
        assert c_neg in dropped
        assert u == 30.0

    def test_fractional_scores_precision(self):
        """Fractional scores with fine decimal variations resolved accurately."""
        c1 = mk_edge_chunk("c1", 10, 25.12345678)
        c2 = mk_edge_chunk("c2", 10, 25.12345679)  # Slightly higher

        sel, dropped, u = solve_exact_01_knapsack([c1, c2], 10)
        assert len(sel) == 1
        assert sel[0].chunk_id == "c2"

    def test_near_equal_floating_point_scores_tie_broken_by_tier2(self):
        """Floating-point scores within 1e-10 treated as equal utility; Tier 2 (weight) picks lighter."""
        c_heavy = mk_edge_chunk("heavy", 8, 50.0000000001)
        c_light = mk_edge_chunk("light", 4, 50.0000000002)

        sel, dropped, u = solve_exact_01_knapsack([c_heavy, c_light], 10)
        assert len(sel) == 1
        assert sel[0].chunk_id == "light"
        assert sel[0].tokens == 4

    def test_exact_budget_fits(self):
        """When combined tokens equal capacity exactly (exact fit)."""
        c1 = mk_edge_chunk("c1", 7, 35.0)
        c2 = mk_edge_chunk("c2", 13, 65.0)

        sel, dropped, u = solve_exact_01_knapsack([c1, c2], 20)
        assert len(sel) == 2
        assert len(dropped) == 0
        assert sum(c.tokens for c in sel) == 20
        assert u == 100.0

    def test_zero_budget_returns_all_dropped(self):
        """Capacity = 0 returns 0 selected, all items in dropped, 0.0 utility."""
        c1 = mk_edge_chunk("c1", 5, 20.0)
        c2 = mk_edge_chunk("c2", 10, 40.0)

        sel, dropped, u = solve_exact_01_knapsack([c1, c2], 0)
        assert sel == []
        assert len(dropped) == 2
        assert u == 0.0


# ==============================================================================
# 3. PROTECTED EVIDENCE EDGE CASES
# ==============================================================================
class TestProtectedEvidenceEdgeCases:

    def test_protected_chunks_never_silently_dropped(self):
        """Protected chunks are guaranteed to be retained when within budget."""
        p1 = mk_edge_chunk("p1", 50, 1000.0, is_protected=True)
        r1 = mk_edge_chunk("r1", 30, 20.0, is_protected=False)

        retained, dropped, rec = solve_knapsack_with_protected_set([p1, r1], net_budget=100)
        assert p1 in retained
        assert r1 in retained
        assert rec is None

    def test_protected_overflow_without_escalation_raises_conflict(self):
        """When protected evidence exceeds budget and cannot split, raises BudgetConflictException."""
        p_big = mk_edge_chunk("p_big", 500, 1000.0, is_protected=True)

        with pytest.raises(BudgetConflictException, match="CRITICAL BUDGET CONFLICT"):
            solve_knapsack_with_protected_set([p_big], net_budget=200, allow_dynamic_escalation=False)

    def test_protected_overflow_splits_into_sub_bundles_when_possible(self):
        """When multiple protected chunks exceed budget but each chunk fits individually."""
        p1 = mk_edge_chunk("p1", 60, 1000.0, is_protected=True)
        p2 = mk_edge_chunk("p2", 60, 1000.0, is_protected=True)

        retained, dropped, rec = solve_knapsack_with_protected_set(
            [p1, p2], net_budget=100, allow_dynamic_escalation=False
        )
        assert rec is not None
        assert rec.status == OptimizationStatus.RECOVERY_SPLIT_BUNDLES
        assert rec.recovery_action == RecoveryAction.SPLIT_TARGETED_BUNDLES
        assert len(rec.bundles) == 2
        assert rec.bundles[0] == [p1]
        assert rec.bundles[1] == [p2]

    def test_duplicate_ids_between_protected_and_regular_chunks(self):
        """Duplicate chunk_id with mixed is_protected flags preserves both instances."""
        c_prot = mk_edge_chunk("dup_id", 30, 100.0, is_protected=True, content="protected version")
        c_reg = mk_edge_chunk("dup_id", 30, 50.0, is_protected=False, content="regular version")

        retained, dropped, rec = solve_knapsack_with_protected_set([c_prot, c_reg], net_budget=70)
        assert len(retained) == 2
        assert c_prot in retained
        assert c_reg in retained
        assert dropped == []
