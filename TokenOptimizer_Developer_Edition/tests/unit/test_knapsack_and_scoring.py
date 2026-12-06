"""Tests for 0-1 Knapsack DP and greedy scoring algorithms."""

import pytest
from token_optimizer.algorithms.scoring_and_knapsack import (
    ScoredChunk,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
    solve_knapsack_with_protected_set,
    BudgetConflictException,
)

def test_knapsack_exact_dp():
    chunks = [
        ScoredChunk("c1", "a", tokens=100, category="code", is_protected=False, score=10.0),
        ScoredChunk("c2", "b", tokens=200, category="code", is_protected=False, score=25.0),
        ScoredChunk("c3", "c", tokens=150, category="code", is_protected=False, score=18.0),
    ]
    # Capacity = 250 -> should select c1+c3 (250 tokens, 28.0 score) over c2 (200 tokens, 25.0 score)
    selected, dropped, score = solve_exact_01_knapsack(chunks, capacity=250)
    assert score == 28.0
    ids = {c.chunk_id for c in selected}
    assert ids == {"c1", "c3"}

def test_protected_chunk_preservation():
    p = ScoredChunk("p1", "critical", tokens=80, category="patch", is_protected=True, score=5.0)
    aux = ScoredChunk("a1", "optional", tokens=100, category="doc", is_protected=False, score=2.0)
    
    selected, dropped, rec = solve_knapsack_with_protected_set([p, aux], net_budget=150)
    assert any(c.chunk_id == "p1" for c in selected)
    assert sum(c.tokens for c in selected) <= 150

def test_zero_budget_conflict():
    p = ScoredChunk("p1", "critical", tokens=50, category="patch", is_protected=True, score=5.0)
    with pytest.raises(BudgetConflictException):
        solve_knapsack_with_protected_set([p], net_budget=0, allow_dynamic_escalation=False)
