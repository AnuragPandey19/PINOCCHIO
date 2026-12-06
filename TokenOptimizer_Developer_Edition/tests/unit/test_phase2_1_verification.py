"""
Phase 2.1 Independent Verification Test Suite for PINOCCHIO v2.4.

Covers:
1. Greedy versus exact knapsack (demonstrating exact optimality vs greedy approximation limits).
2. Duplicate chunk identity (different content, different protection, equal tokens/scores, permutations, repeated runs).
3. 100 deterministic randomized small datasets individually parametrized and verified against an independent brute-force reference oracle (SEED=20261128).
4. Comprehensive dependency graph verification (multiple symbols, multiple targets, multi-hop, cycles, missing targets, duplicate edges, normalized paths, deterministic traversal).
"""

import itertools
import random
import pytest
from typing import List, Tuple, Dict, Any

from token_optimizer.algorithms.scoring_and_knapsack import (
    ScoredChunk,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
)
from token_optimizer.algorithms.semantic_dependency_engine import (
    MultiHopDependencyGraph,
    MultiHopDependencyNode,
    SemanticDependencyEdge,
    DependencyTier,
)


def mk_test_chunk(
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
# Independent Brute-Force Reference Oracle (Pure Math - No Production Logic)
# ==============================================================================
def reference_brute_force_oracle(
    chunks: List[ScoredChunk],
    capacity: int,
) -> Tuple[float, int, List[str]]:
    """
    Independent brute-force reference oracle computing the exact global optimum
    over all 2^N subsets under 3-tier objective:
      Tier 1: Maximize total utility.
      Tier 2: Minimize total token consumption.
      Tier 3: Lexicographically smallest sorted chunk ID tuple.
    """
    best_utility = -1.0
    best_tokens = float("inf")
    best_ids: List[str] = []

    valid_candidates = [c for c in chunks if c.score > 0 and c.tokens <= capacity]
    n = len(valid_candidates)

    for r in range(n + 1):
        for combo in itertools.combinations(valid_candidates, r):
            tot_w = sum(c.tokens for c in combo)
            if tot_w <= capacity:
                tot_u = round(sum(c.score for c in combo), 8)
                sorted_ids = sorted([c.chunk_id for c in combo])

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
# SECTION 1: Greedy vs Exact Knapsack & Documented Heuristic Limitations
# ==============================================================================
class TestGreedyVsExactKnapsack:

    def test_greedy_fails_to_find_global_optimum_suboptimal_density_trap(self):
        """
        Demonstrates the classic knapsack failure mode where greedy density
        selection falls into a suboptimal solution while exact DP finds the global optimum.
        
        Capacity = 10
        Item 1: Tokens = 6, Score = 7.2  (Density = 1.20)
        Item 2: Tokens = 5, Score = 5.5  (Density = 1.10)
        Item 3: Tokens = 5, Score = 5.5  (Density = 1.10)
        
        Greedy picks Item 1 (density 1.20, weight 6). Remaining capacity = 4.
        Items 2 and 3 cannot fit (weight 5 > 4).
        Greedy Total Utility = 7.2, Tokens = 6.
        
        Exact DP picks Items 2 and 3 (weight 5 + 5 = 10 <= 10).
        Exact DP Total Utility = 11.0, Tokens = 10.
        
        Greedy utility is only 65.45% of optimal.
        """
        item1 = mk_test_chunk("trap_item", 6, 7.2, content="greedy trap")
        item2 = mk_test_chunk("opt_pair_1", 5, 5.5, content="optimal pair part 1")
        item3 = mk_test_chunk("opt_pair_2", 5, 5.5, content="optimal pair part 2")
        items = [item1, item2, item3]
        capacity = 10

        exact_sel, exact_dropped, exact_util = solve_exact_01_knapsack(items, capacity)
        greedy_sel, greedy_dropped, greedy_util = solve_greedy_density_knapsack(items, capacity)

        # Exact DP selects items 2 and 3
        exact_ids = sorted(c.chunk_id for c in exact_sel)
        assert exact_ids == ["opt_pair_1", "opt_pair_2"]
        assert round(exact_util, 2) == 11.0
        assert sum(c.tokens for c in exact_sel) == 10

        # Greedy selects only item 1
        greedy_ids = sorted(c.chunk_id for c in greedy_sel)
        assert greedy_ids == ["trap_item"]
        assert round(greedy_util, 2) == 7.2
        assert sum(c.tokens for c in greedy_sel) == 6

        # Prove exact DP strictly outperforms greedy
        assert exact_util > greedy_util
        assert exact_util - greedy_util >= 3.8

    def test_exact_matches_brute_force_on_greedy_trap(self):
        item1 = mk_test_chunk("trap_item", 6, 7.2)
        item2 = mk_test_chunk("opt_pair_1", 5, 5.5)
        item3 = mk_test_chunk("opt_pair_2", 5, 5.5)
        items = [item1, item2, item3]

        oracle_u, oracle_w, oracle_ids = reference_brute_force_oracle(items, 10)
        sel, dropped, u = solve_exact_01_knapsack(items, 10)
        sel_ids = sorted(c.chunk_id for c in sel)

        assert abs(u - oracle_u) < 1e-6
        assert sum(c.tokens for c in sel) == oracle_w
        assert sel_ids == oracle_ids


# ==============================================================================
# SECTION 2: Duplicate Chunk Identity & Stable Instance Preservation
# ==============================================================================
class TestDuplicateChunkIdentity:

    def test_duplicate_chunk_ids_with_different_source_content(self):
        """Duplicate IDs with distinct source code content are distinguished deterministically."""
        c1 = mk_test_chunk("shared_id", 10, 50.0, content="def foo(): return 1")
        c2 = mk_test_chunk("shared_id", 10, 50.0, content="def foo(): return 2")
        
        # Budget can fit only 1
        sel, dropped, u = solve_exact_01_knapsack([c1, c2], 10)
        assert len(sel) == 1
        assert len(dropped) == 1
        assert sel[0].content == "def foo(): return 1"  # Lexicographical content tie-break
        assert dropped[0].content == "def foo(): return 2"

    def test_duplicate_chunk_ids_with_different_protection_flags(self):
        """Protected instances are prioritized in tie-breaks over unprotected instances."""
        c_unprot = mk_test_chunk("chunk_X", 10, 50.0, content="code", is_protected=False)
        c_prot = mk_test_chunk("chunk_X", 10, 50.0, content="code", is_protected=True)

        # Budget fits only 1
        sel, dropped, u = solve_exact_01_knapsack([c_unprot, c_prot], 10)
        assert len(sel) == 1
        assert sel[0].is_protected is True
        assert dropped[0].is_protected is False

    def test_duplicate_chunk_ids_equal_tokens_and_scores_both_fit(self):
        """Both duplicate instances are selected when capacity allows, without loss."""
        c1 = mk_test_chunk("dup", 5, 25.0, content="inst 1")
        c2 = mk_test_chunk("dup", 5, 25.0, content="inst 2")

        sel, dropped, u = solve_exact_01_knapsack([c1, c2], 10)
        assert len(sel) == 2
        assert len(dropped) == 0
        assert sum(c.tokens for c in sel) == 10
        assert round(u, 2) == 50.0
        # Check both contents exist
        contents = {c.content for c in sel}
        assert contents == {"inst 1", "inst 2"}

    def test_duplicate_chunk_ids_permutation_invariance(self):
        """Permuting input order produces the identical logical selection."""
        c1 = mk_test_chunk("dup", 4, 30.0, content="A")
        c2 = mk_test_chunk("dup", 6, 30.0, content="B")
        c3 = mk_test_chunk("other", 5, 20.0, content="C")

        # Capacity = 10
        baseline_sel, _, baseline_u = solve_exact_01_knapsack([c1, c2, c3], 10)
        baseline_contents = [c.content for c in baseline_sel]

        for perm in itertools.permutations([c1, c2, c3]):
            sel, dropped, u = solve_exact_01_knapsack(list(perm), 10)
            assert [c.content for c in sel] == baseline_contents
            assert abs(u - baseline_u) < 1e-6
            assert len(sel) + len(dropped) == 3

    def test_repeated_executions_consistency(self):
        """Executing 50 repeated runs produces identical results without memory address jitter."""
        c1 = mk_test_chunk("id_1", 8, 40.0, content="alpha")
        c2 = mk_test_chunk("id_1", 8, 40.0, content="beta")
        c3 = mk_test_chunk("id_2", 12, 60.0, content="gamma")

        first_sel, _, first_u = solve_exact_01_knapsack([c1, c2, c3], 16)
        first_keys = [(c.chunk_id, c.content) for c in first_sel]

        for _ in range(50):
            sel, dropped, u = solve_exact_01_knapsack([c1, c2, c3], 16)
            run_keys = [(c.chunk_id, c.content) for c in sel]
            assert run_keys == first_keys
            assert abs(u - first_u) < 1e-6


# ==============================================================================
# SECTION 3: 100 Deterministic Randomized Small Datasets (Fixed Seed: 20261128)
# ==============================================================================
def _generate_100_datasets() -> List[Dict[str, Any]]:
    rng = random.Random(20261128)
    pool_ids = ["chunk_A", "chunk_B", "chunk_C", "chunk_D", "chunk_E"]
    datasets = []

    for case_idx in range(100):
        num_items = rng.randint(4, 10)  # 2^10 = 1024 subsets max
        items = []
        for item_idx in range(num_items):
            cid = rng.choice(pool_ids)  # Guaranteed duplicate IDs
            tok = rng.randint(1, 20)
            score = round(rng.uniform(5.0, 50.0), 1)
            content = f"content_{cid}_{item_idx}"
            cat = rng.choice(["code", "test", "config"])
            prot = rng.choice([False, False, True])
            items.append(mk_test_chunk(cid, tok, score, content, cat, prot))

        total_tokens = sum(c.tokens for c in items)
        capacity = rng.randint(min(c.tokens for c in items), max(total_tokens // 2, min(c.tokens for c in items) + 5))

        datasets.append({
            "case_id": f"case_{case_idx:03d}",
            "case_idx": case_idx,
            "items": items,
            "capacity": capacity,
        })
    return datasets


DATASETS_100 = _generate_100_datasets()


class TestRandomizedIndependentOracle100Cases:
    """
    Evaluates 100 individually parametrized knapsack problem instances against the
    independent reference brute-force oracle.
    Fixed Seed: 20261128.
    """

    @pytest.mark.parametrize("dataset", DATASETS_100, ids=[d["case_id"] for d in DATASETS_100])
    def test_randomized_oracle_match(self, dataset: Dict[str, Any]):
        case_idx = dataset["case_idx"]
        items = dataset["items"]
        capacity = dataset["capacity"]

        # Independent brute force reference
        oracle_util, oracle_tokens, oracle_ids = reference_brute_force_oracle(items, capacity)

        # Production exact solver
        prod_sel, prod_dropped, prod_util = solve_exact_01_knapsack(items, capacity)
        prod_tokens = sum(c.tokens for c in prod_sel)
        prod_ids = sorted(c.chunk_id for c in prod_sel)

        # Assertions
        assert abs(prod_util - oracle_util) < 1e-6, (
            f"Case {case_idx}: utility mismatch: prod={prod_util} vs oracle={oracle_util}"
        )
        assert prod_tokens == oracle_tokens, (
            f"Case {case_idx}: token mismatch: prod={prod_tokens} vs oracle={oracle_tokens}"
        )
        assert prod_ids == oracle_ids, (
            f"Case {case_idx}: selected ID mismatch: prod={prod_ids} vs oracle={oracle_ids}"
        )
        assert prod_tokens <= capacity, (
            f"Case {case_idx}: budget exceeded: tokens={prod_tokens} > capacity={capacity}"
        )
        assert len(prod_sel) + len(prod_dropped) == len(items), (
            f"Case {case_idx}: item count loss: {len(prod_sel)} + {len(prod_dropped)} != {len(items)}"
        )


# ==============================================================================
# SECTION 4: Comprehensive Dependency Graph Verification
# ==============================================================================
class TestComprehensiveDependencyGraph:

    def test_multiple_symbols_per_file(self):
        graph = MultiHopDependencyGraph()
        s1 = MultiHopDependencyNode("svc.py::UserSvc::L1-20", "svc.py", "class UserSvc", 20, "caller")
        s2 = MultiHopDependencyNode("svc.py::AuthSvc::L21-40", "svc.py", "class AuthSvc", 20, "caller")
        s3 = MultiHopDependencyNode("svc.py::TokenVal::L41-60", "svc.py", "class TokenVal", 20, "caller")
        db = MultiHopDependencyNode("db.py::Client::L1-10", "db.py", "class Client", 15, "callee")

        for n in [s1, s2, s3, db]:
            graph.add_node(n)

        # File-level edge: svc.py imports db.py
        edge = SemanticDependencyEdge(
            caller_symbol=None,
            callee_name="Client",
            source_file="svc.py",
            target_file="db.py",
            tier=DependencyTier.TIER1_RESOLVED,
        )
        graph.add_edge(edge)

        # All 3 symbol nodes must have received the outgoing edge
        assert len(s1.outgoing_edges) == 1
        assert len(s2.outgoing_edges) == 1
        assert len(s3.outgoing_edges) == 1

    def test_multiple_target_files(self):
        graph = MultiHopDependencyGraph()
        caller = MultiHopDependencyNode("ctrl.py::handle::L1-30", "ctrl.py", "def handle", 30, "caller")
        t1 = MultiHopDependencyNode("auth.py::verify::L1-10", "auth.py", "def verify", 10, "callee")
        t2 = MultiHopDependencyNode("db.py::query::L1-10", "db.py", "def query", 10, "callee")
        t3 = MultiHopDependencyNode("log.py::log::L1-10", "log.py", "def log", 10, "callee")

        for n in [caller, t1, t2, t3]:
            graph.add_node(n)

        graph.add_edge(SemanticDependencyEdge("handle", "verify", "ctrl.py", "auth.py", tier=DependencyTier.TIER1_RESOLVED))
        graph.add_edge(SemanticDependencyEdge("handle", "query", "ctrl.py", "db.py", tier=DependencyTier.TIER1_RESOLVED))
        graph.add_edge(SemanticDependencyEdge("handle", "log", "ctrl.py", "log.py", tier=DependencyTier.TIER1_RESOLVED))

        closure = graph.traverse_dependency_closure(["ctrl.py::handle::L1-30"], max_depth=2)
        assert "auth.py::verify::L1-10" in closure["retained_chunk_ids"]
        assert "db.py::query::L1-10" in closure["retained_chunk_ids"]
        assert "log.py::log::L1-10" in closure["retained_chunk_ids"]
        assert len(closure["visited_edges"]) == 3

    def test_multi_hop_dependencies(self):
        graph = MultiHopDependencyGraph()
        n1 = MultiHopDependencyNode("hop1.py", "hop1.py", "code", 10, "caller")
        n2 = MultiHopDependencyNode("hop2.py", "hop2.py", "code", 10, "inter")
        n3 = MultiHopDependencyNode("hop3.py", "hop3.py", "code", 10, "inter")
        n4 = MultiHopDependencyNode("hop4.py", "hop4.py", "code", 10, "target")

        for n in [n1, n2, n3, n4]:
            graph.add_node(n)

        graph.add_edge(SemanticDependencyEdge(None, "hop2", "hop1.py", "hop2.py", tier=DependencyTier.TIER1_RESOLVED))
        graph.add_edge(SemanticDependencyEdge(None, "hop3", "hop2.py", "hop3.py", tier=DependencyTier.TIER1_RESOLVED))
        graph.add_edge(SemanticDependencyEdge(None, "hop4", "hop3.py", "hop4.py", tier=DependencyTier.TIER1_RESOLVED))

        # Depth 2: should reach hop1, hop2, hop3 but NOT hop4
        c2 = graph.traverse_dependency_closure(["hop1.py"], max_depth=2)
        assert "hop2.py" in c2["retained_chunk_ids"]
        assert "hop3.py" in c2["retained_chunk_ids"]
        assert "hop4.py" not in c2["retained_chunk_ids"]

        # Depth 3: should reach hop4
        c3 = graph.traverse_dependency_closure(["hop1.py"], max_depth=3)
        assert "hop4.py" in c3["retained_chunk_ids"]

    def test_cyclic_dependencies(self):
        graph = MultiHopDependencyGraph()
        n_a = MultiHopDependencyNode("node_A.py", "node_A.py", "code", 10, "caller")
        n_b = MultiHopDependencyNode("node_B.py", "node_B.py", "code", 10, "inter")
        n_c = MultiHopDependencyNode("node_C.py", "node_C.py", "code", 10, "inter")

        for n in [n_a, n_b, n_c]:
            graph.add_node(n)

        # Cycle: A -> B -> C -> A
        graph.add_edge(SemanticDependencyEdge(None, "B", "node_A.py", "node_B.py", tier=DependencyTier.TIER1_RESOLVED))
        graph.add_edge(SemanticDependencyEdge(None, "C", "node_B.py", "node_C.py", tier=DependencyTier.TIER1_RESOLVED))
        graph.add_edge(SemanticDependencyEdge(None, "A", "node_C.py", "node_A.py", tier=DependencyTier.TIER1_RESOLVED))

        closure = graph.traverse_dependency_closure(["node_A.py"], max_depth=5)
        assert len(closure["cycles_detected"]) >= 1
        assert "node_A.py" in closure["retained_chunk_ids"]
        assert "node_B.py" in closure["retained_chunk_ids"]
        assert "node_C.py" in closure["retained_chunk_ids"]

    def test_missing_target_symbols_handled_safely(self):
        graph = MultiHopDependencyGraph()
        n_a = MultiHopDependencyNode("a.py", "a.py", "code", 10, "caller")
        graph.add_node(n_a)

        # Edge pointing to non-existent module
        edge_missing = SemanticDependencyEdge(None, "missing_fn", "a.py", "non_existent.py", tier=DependencyTier.TIER3_UNRESOLVED)
        graph.add_edge(edge_missing)

        # Must not crash
        closure = graph.traverse_dependency_closure(["a.py"], max_depth=2)
        assert "a.py" in closure["retained_chunk_ids"]
        assert edge_missing in closure["visited_edges"]

    def test_duplicate_edges_suppression(self):
        graph = MultiHopDependencyGraph()
        n1 = MultiHopDependencyNode("x.py", "x.py", "code", 10, "caller")
        n2 = MultiHopDependencyNode("y.py", "y.py", "code", 10, "callee")
        graph.add_node(n1)
        graph.add_node(n2)

        edge1 = SemanticDependencyEdge("f", "g", "x.py", "y.py", tier=DependencyTier.TIER1_RESOLVED)
        edge2 = SemanticDependencyEdge("f", "g", "x.py", "y.py", tier=DependencyTier.TIER1_RESOLVED)

        graph.add_edge(edge1)
        graph.add_edge(edge2)

        assert len(graph.edges) == 1
        assert len(n1.outgoing_edges) == 1

    def test_relative_and_normalized_paths(self):
        graph = MultiHopDependencyGraph()
        n = MultiHopDependencyNode("./src/mod.py::fn::L1-10", ".\\src\\mod.py", "def fn", 10, "caller")
        graph.add_node(n)

        edge = SemanticDependencyEdge("fn", "target", "src/mod.py", "src/lib.py", tier=DependencyTier.TIER1_RESOLVED)
        graph.add_edge(edge)

        assert len(n.outgoing_edges) == 1
        assert n.outgoing_edges[0].target_file == "src/lib.py"

    def test_deterministic_traversal(self):
        graph = MultiHopDependencyGraph()
        root = MultiHopDependencyNode("root.py", "root.py", "code", 10, "caller")
        graph.add_node(root)

        for name in ["t_5", "t_2", "t_8", "t_1", "t_9", "t_3", "t_7", "t_4", "t_6", "t_0"]:
            tn = MultiHopDependencyNode(f"{name}.py", f"{name}.py", "code", 5, "callee")
            graph.add_node(tn)
            graph.add_edge(SemanticDependencyEdge(None, name, "root.py", f"{name}.py", tier=DependencyTier.TIER1_RESOLVED))

        first_closure = graph.traverse_dependency_closure(["root.py"], max_depth=2)
        first_visited_order = [e.target_file for e in first_closure["visited_edges"]]

        for _ in range(20):
            c = graph.traverse_dependency_closure(["root.py"], max_depth=2)
            visited_order = [e.target_file for e in c["visited_edges"]]
            assert visited_order == first_visited_order
