"""
Phase 2 Correctness Test Suite for PINOCCHIO v2.4.
Verifies:
- ISSUE-01: Knapsack input validation (type checking, negative value rejection, zero capacity, empty inputs)
- ISSUE-06: 3-tier tie-breaking (utility max -> token min -> lexicographical chunk_id), permutation invariance, duplicate chunk IDs, and brute-force oracle comparison.
- ISSUE-10: MultiHopDependencyGraph file-to-symbol mapping, cycle handling, duplicate edge suppression.
"""

import itertools
import pytest
from typing import List, Tuple
from token_optimizer.algorithms.scoring_and_knapsack import (
    ScoredChunk,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
    solve_knapsack_with_protected_set,
)
from token_optimizer.algorithms.semantic_dependency_engine import (
    MultiHopDependencyGraph,
    MultiHopDependencyNode,
    SemanticDependencyEdge,
    DependencyTier,
)


def mk_chunk(
    chunk_id: str,
    tokens: int,
    score: float,
    content: str = "content",
    category: str = "code",
    is_protected: bool = False,
) -> ScoredChunk:
    c = ScoredChunk(
        chunk_id=chunk_id,
        content=content,
        tokens=tokens,
        category=category,
        is_protected=is_protected,
        score=score,
    )
    if tokens > 0:
        c.density = score / tokens
    return c


# ==============================================================================
# Independent Brute-Force Oracle for 3-Tier Tie-Breaking
# ==============================================================================
def brute_force_oracle(chunks: List[ScoredChunk], capacity: int) -> Tuple[float, int, List[str]]:
    """
    Independent brute-force reference oracle that solves 0/1 knapsack with exact
    3-tier objective:
      Tier 1: Maximize total utility.
      Tier 2: Minimize total tokens among equal-utility solutions.
      Tier 3: Lexicographically smallest sorted chunk IDs among remaining ties.
    """
    best_utility = -1.0
    best_tokens = float("inf")
    best_ids = []

    # Iterate over all 2^N subsets
    n = len(chunks)
    for r in range(n + 1):
        for combo in itertools.combinations(chunks, r):
            tot_w = sum(c.tokens for c in combo)
            if tot_w <= capacity:
                tot_u = sum(c.score for c in combo)
                sorted_ids = sorted([c.chunk_id for c in combo])

                # Compare 3 tiers:
                # Tier 1: higher utility is better
                # Tier 2: lower tokens is better
                # Tier 3: lexicographically smaller sorted IDs is better
                is_better = False
                if tot_u > best_utility + 1e-9:
                    is_better = True
                elif abs(tot_u - best_utility) <= 1e-9:
                    if tot_w < best_tokens:
                        is_better = True
                    elif tot_w == best_tokens:
                        if sorted_ids < best_ids:
                            is_better = True

                if is_better:
                    best_utility = tot_u
                    best_tokens = tot_w
                    best_ids = sorted_ids

    if best_utility < 0:
        return 0.0, 0, []
    return best_utility, best_tokens, best_ids


# ==============================================================================
# ISSUE-01: Input Validation Tests
# ==============================================================================
class TestKnapsackInputValidation:

    def test_float_tokens_in_scored_chunk_rejected(self):
        with pytest.raises(TypeError, match="must be integers"):
            mk_chunk("c1", 10.5, 50.0)

    def test_zero_or_negative_tokens_in_scored_chunk_rejected(self):
        with pytest.raises(ValueError, match="strictly positive"):
            mk_chunk("c1", 0, 50.0)
        with pytest.raises(ValueError, match="strictly positive"):
            mk_chunk("c1", -5, 50.0)

    def test_exact_knapsack_float_capacity_rejected(self):
        c = mk_chunk("c1", 10, 50.0)
        with pytest.raises(TypeError, match="must be an integer"):
            solve_exact_01_knapsack([c], 100.5)

    def test_exact_knapsack_negative_capacity_rejected(self):
        c = mk_chunk("c1", 10, 50.0)
        with pytest.raises(ValueError, match="must be non-negative"):
            solve_exact_01_knapsack([c], -10)

    def test_greedy_knapsack_float_capacity_rejected(self):
        c = mk_chunk("c1", 10, 50.0)
        with pytest.raises(TypeError, match="must be an integer"):
            solve_greedy_density_knapsack([c], 100.5)

    def test_greedy_knapsack_negative_capacity_rejected(self):
        c = mk_chunk("c1", 10, 50.0)
        with pytest.raises(ValueError, match="must be non-negative"):
            solve_greedy_density_knapsack([c], -10)

    def test_protected_knapsack_float_budget_rejected(self):
        c = mk_chunk("c1", 10, 50.0)
        with pytest.raises(TypeError, match="must be an integer"):
            solve_knapsack_with_protected_set([c], 100.5)

    def test_exact_knapsack_zero_capacity_returns_empty(self):
        c = mk_chunk("c1", 10, 50.0)
        selected, dropped, total_score = solve_exact_01_knapsack([c], 0)
        assert selected == []
        assert len(dropped) == 1
        assert total_score == 0.0

    def test_exact_knapsack_empty_items_returns_empty(self):
        selected, dropped, total_score = solve_exact_01_knapsack([], 100)
        assert selected == []
        assert dropped == []
        assert total_score == 0.0


# ==============================================================================
# ISSUE-06: 3-Tier Tie-Breaking & Permutation Invariance Tests
# ==============================================================================
class TestKnapsackTieBreaking:

    def test_tier2_equal_utility_different_weights_prefers_lower_weight(self):
        c_heavy = mk_chunk("heavy", 6, 100.0)
        c_light = mk_chunk("light", 4, 100.0)

        selected, dropped, score = solve_exact_01_knapsack([c_heavy, c_light], 8)
        assert len(selected) == 1
        assert selected[0].chunk_id == "light"
        assert selected[0].tokens == 4
        assert score == 100.0

    def test_tier3_equal_utility_equal_weights_lexicographical_order(self):
        c_z = mk_chunk("z_chunk", 10, 50.0)
        c_a = mk_chunk("a_chunk", 10, 50.0)

        selected, dropped, score = solve_exact_01_knapsack([c_z, c_a], 15)
        assert len(selected) == 1
        assert selected[0].chunk_id == "a_chunk"
        assert selected[0].tokens == 10
        assert score == 50.0

    def test_permutation_invariance_across_all_orders(self):
        items = [
            mk_chunk("id_C", 5, 20.0),
            mk_chunk("id_A", 5, 20.0),
            mk_chunk("id_B", 3, 20.0),  # Lighter, same utility
            mk_chunk("id_D", 10, 40.0),
        ]
        capacity = 12

        baseline_selected, baseline_dropped, baseline_score = solve_exact_01_knapsack(items, capacity)
        baseline_ids = sorted([c.chunk_id for c in baseline_selected])
        baseline_tokens = sum(c.tokens for c in baseline_selected)

        for perm in itertools.permutations(items):
            sel, dropped, sc = solve_exact_01_knapsack(list(perm), capacity)
            sel_ids = sorted([c.chunk_id for c in sel])
            sel_tokens = sum(c.tokens for c in sel)
            assert sel_ids == baseline_ids, f"Failed permutation invariance on {perm}"
            assert sel_tokens == baseline_tokens
            assert sc == baseline_score

    def test_brute_force_oracle_match_small_dataset(self):
        chunks = [
            mk_chunk("c1", 3, 10.0),
            mk_chunk("c2", 4, 15.0),
            mk_chunk("c3", 2, 10.0),
            mk_chunk("c4", 5, 25.0),
            mk_chunk("c5", 6, 25.0),
            mk_chunk("c6", 1, 5.0),
            mk_chunk("c7", 4, 15.0),
        ]
        for cap in [5, 8, 10, 12, 15, 20]:
            oracle_u, oracle_w, oracle_ids = brute_force_oracle(chunks, cap)
            sel, dropped, sc = solve_exact_01_knapsack(chunks, cap)
            sel_ids = sorted([c.chunk_id for c in sel])
            sel_tokens = sum(c.tokens for c in sel)

            assert abs(sc - oracle_u) < 1e-6, f"Capacity {cap}: score mismatch {sc} vs oracle {oracle_u}"
            assert sel_tokens == oracle_w, f"Capacity {cap}: token mismatch {sel_tokens} vs oracle {oracle_w}"
            assert sel_ids == oracle_ids, f"Capacity {cap}: ID mismatch {sel_ids} vs oracle {oracle_ids}"

    def test_duplicate_chunk_ids_preserved(self):
        c1 = mk_chunk("dup_id", 5, 20.0, content="instance 1")
        c2 = mk_chunk("dup_id", 5, 20.0, content="instance 2")
        selected, dropped, score = solve_exact_01_knapsack([c1, c2], 12)
        assert len(selected) == 2
        assert sum(c.tokens for c in selected) == 10
        assert score == 40.0
        assert id(selected[0]) != id(selected[1])


# ==============================================================================
# ISSUE-10: Dependency Graph File-to-Symbol Mapping Tests
# ==============================================================================
class TestDependencyGraphFileToSymbol:

    def test_file_to_nodes_mapping_and_edge_resolution(self):
        graph = MultiHopDependencyGraph()

        node1 = MultiHopDependencyNode(
            chunk_id="app.py::main::L1-L15",
            file_path="app.py",
            content="def main(): pass",
            tokens=40,
            category="caller",
        )
        node2 = MultiHopDependencyNode(
            chunk_id="app.py::helper::L16-L30",
            file_path="app.py",
            content="def helper(): pass",
            tokens=30,
            category="caller",
        )
        node3 = MultiHopDependencyNode(
            chunk_id="utils.py::format::L1-L10",
            file_path="utils.py",
            content="def format(): pass",
            tokens=20,
            category="callee",
        )

        graph.add_node(node1)
        graph.add_node(node2)
        graph.add_node(node3)

        assert len(graph._file_to_nodes["app.py"]) == 2
        assert len(graph._file_to_nodes["utils.py"]) == 1

        edge = SemanticDependencyEdge(
            caller_symbol="main",
            callee_name="format",
            source_file="app.py",
            target_file="utils.py",
            tier=DependencyTier.TIER1_RESOLVED,
            resolution_confidence=1.0,
            dependency_importance=0.9,
            protection_priority=0.0,
            token_cost=20,
        )
        graph.add_edge(edge)

        # Both symbol nodes in app.py should now have outgoing edges to utils.py
        app_main_edges = node1.outgoing_edges
        assert len(app_main_edges) == 1
        assert app_main_edges[0].target_file == "utils.py"

        app_helper_edges = node2.outgoing_edges
        assert len(app_helper_edges) == 1
        assert app_helper_edges[0].target_file == "utils.py"

    def test_duplicate_edge_suppression(self):
        graph = MultiHopDependencyGraph()
        node_a = MultiHopDependencyNode("a.py::fn::L1-5", "a.py", "def fn(): pass", 10, "caller")
        node_b = MultiHopDependencyNode("b.py::fn::L1-5", "b.py", "def fn(): pass", 10, "callee")
        graph.add_node(node_a)
        graph.add_node(node_b)

        edge1 = SemanticDependencyEdge(
            caller_symbol="fn",
            callee_name="fn",
            source_file="a.py",
            target_file="b.py",
            tier=DependencyTier.TIER1_RESOLVED,
            resolution_confidence=1.0,
        )
        edge2 = SemanticDependencyEdge(
            caller_symbol="fn",
            callee_name="fn",
            source_file="a.py",
            target_file="b.py",
            tier=DependencyTier.TIER1_RESOLVED,
            resolution_confidence=1.0,
        )

        graph.add_edge(edge1)
        graph.add_edge(edge2)

        # Duplicate edge should be suppressed
        assert len(graph.edges) == 1
        assert len(node_a.outgoing_edges) == 1

    def test_graph_cycles_handled_safely(self):
        graph = MultiHopDependencyGraph()
        node_a = MultiHopDependencyNode("a.py", "a.py", "def f(): pass", 10, "patch", is_protected=True)
        node_b = MultiHopDependencyNode("b.py", "b.py", "def g(): pass", 10, "callee")
        graph.add_node(node_a)
        graph.add_node(node_b)

        # Cyclic dependency A -> B and B -> A
        graph.add_edge(SemanticDependencyEdge(
            caller_symbol="f", callee_name="g", source_file="a.py", target_file="b.py", tier=DependencyTier.TIER1_RESOLVED
        ))
        graph.add_edge(SemanticDependencyEdge(
            caller_symbol="g", callee_name="f", source_file="b.py", target_file="a.py", tier=DependencyTier.TIER1_RESOLVED
        ))

        closure = graph.traverse_dependency_closure(["a.py"], max_depth=3)
        assert "a.py" in closure["retained_chunk_ids"]
        assert "b.py" in closure["retained_chunk_ids"]
        assert len(closure["cycles_detected"]) >= 1
