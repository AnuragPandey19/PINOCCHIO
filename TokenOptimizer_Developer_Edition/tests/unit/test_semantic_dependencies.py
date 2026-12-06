"""Tests for 3-tier semantic dependency engine."""

import pytest
from token_optimizer.algorithms.semantic_dependency_engine import (
    DependencyTier,
    MultiHopDependencyGraph,
    MultiHopDependencyNode,
    SemanticDependencyEdge,
    SemanticSymbolResolver,
    EvidencePurityCalculator,
)

def test_symbol_resolver_tiers():
    imports = {"service": "./services/payment"}
    symbols = {"validateUser": "./auth/user"}
    
    tier, target, conf = SemanticSymbolResolver.resolve_alias_or_import(
        callee_receiver=None, callee_name="validateUser",
        import_table=imports, symbol_table=symbols
    )
    assert tier == DependencyTier.TIER1_RESOLVED
    assert conf == 1.0

    tier, target, conf = SemanticSymbolResolver.resolve_alias_or_import(
        callee_receiver="service", callee_name="charge",
        import_table=imports, symbol_table=symbols
    )
    assert tier == DependencyTier.TIER1_RESOLVED
    assert conf >= 0.9

def test_graph_multi_hop_traversal():
    graph = MultiHopDependencyGraph()
    n1 = MultiHopDependencyNode(chunk_id="root", file_path="a.py", content="def root(): pass", tokens=50, category="patch", is_protected=True)
    n2 = MultiHopDependencyNode(chunk_id="b_func", file_path="b.py", content="def b_func(): pass", tokens=50, category="caller", is_protected=False)
    graph.add_node(n1)
    graph.add_node(n2)
    graph.add_edge(SemanticDependencyEdge(
        caller_symbol="root", callee_name="b_func", source_file="root",
        tier=DependencyTier.TIER1_RESOLVED, resolution_confidence=1.0,
        dependency_importance=0.9, protection_priority=0.0, token_cost=50,
        target_file="b_func"
    ))
    
    closure = graph.traverse_dependency_closure(root_chunk_ids=["root"], max_depth=2)
    assert "b_func" in closure["retained_chunk_ids"]
