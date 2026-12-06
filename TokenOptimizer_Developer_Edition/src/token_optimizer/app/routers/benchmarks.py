"""Benchmark Lab router for comparing 0-1 Knapsack DP vs Greedy Density."""

from __future__ import annotations

import time
from typing import List

from fastapi import APIRouter

from token_optimizer.algorithms.scoring_and_knapsack import (
    ScoredChunk,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
)
from token_optimizer.app.models import (
    BenchmarkComparisonItem,
    BenchmarkRunRequest,
    BenchmarkRunResponse,
)
from token_optimizer.app.storage import add_benchmark_record, get_benchmark_history

router = APIRouter(prefix="/api/benchmarks", tags=["Benchmarks"])


@router.get("/history")
def list_benchmark_history():
    """Returns past benchmark execution records."""
    return get_benchmark_history()


@router.post("/run", response_model=BenchmarkRunResponse)
def execute_benchmark(req: BenchmarkRunRequest) -> BenchmarkRunResponse:
    """Executes Knapsack DP vs Greedy benchmarks across requested budgets."""
    budgets = req.budgets or [500, 1000, 1500, 2000]
    # Filter non-positive budgets or empty
    sanitized_budgets = [max(1, b) for b in budgets if isinstance(b, int) and b > 0]
    if not sanitized_budgets:
        sanitized_budgets = [500, 1000, 1500, 2000]

    n_items = min(500, max(1, req.item_count))

    # Generate deterministic items
    items = [
        ScoredChunk(
            chunk_id=f"bench_chunk_{i}",
            content=f"def benchmark_symbol_{i}(): pass",
            tokens=(i * 17) % 180 + 15,
            category="caller" if i % 3 == 0 else "core_dependency",
            is_protected=False,
            score=(i * 2.3) % 25 + 1.0,
        )
        for i in range(n_items)
    ]

    comparisons: List[BenchmarkComparisonItem] = []
    total_opt = 0.0
    total_speedup = 0.0

    for b in sanitized_budgets:
        # Exact 0-1 Knapsack DP
        t0 = time.perf_counter()
        dp_sel, dp_dropped, dp_score = solve_exact_01_knapsack(items, b)
        dp_ms = (time.perf_counter() - t0) * 1000
        dp_tok = sum(c.tokens for c in dp_sel)
        dp_dropped_tok = sum(c.tokens for c in dp_dropped)

        # Greedy Density Knapsack
        t1 = time.perf_counter()
        gr_sel, gr_dropped, gr_score = solve_greedy_density_knapsack(items, b)
        gr_ms = (time.perf_counter() - t1) * 1000
        gr_tok = sum(c.tokens for c in gr_sel)
        gr_dropped_tok = sum(c.tokens for c in gr_dropped)

        opt_ratio = (gr_score / dp_score) if dp_score > 0 else 1.0
        speedup = (dp_ms / max(0.001, gr_ms)) if gr_ms > 0 else 1.0

        total_opt += opt_ratio
        total_speedup += speedup

        comparisons.append(
            BenchmarkComparisonItem(
                budget=b,
                dp_items=len(dp_sel),
                dp_tokens=dp_tok,
                dp_score=round(dp_score, 2),
                dp_dropped_items=len(dp_dropped),
                dp_dropped_tokens=dp_dropped_tok,
                dp_runtime_ms=round(dp_ms, 3),
                greedy_items=len(gr_sel),
                greedy_tokens=gr_tok,
                greedy_score=round(gr_score, 2),
                greedy_dropped_items=len(gr_dropped),
                greedy_dropped_tokens=gr_dropped_tok,
                greedy_runtime_ms=round(gr_ms, 3),
                optimality_ratio=round(opt_ratio, 4),
            )
        )

    count_b = max(1, len(sanitized_budgets))
    avg_opt = round(total_opt / count_b, 4)
    avg_speedup = round(total_speedup / count_b, 1)

    resp = BenchmarkRunResponse(
        timestamp=time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        benchmark_type=req.benchmark_type,
        dataset_name=f"Deterministic Synthetic Code Pool ({n_items} items)",
        item_count=n_items,
        comparisons=comparisons,
        average_optimality_ratio=avg_opt,
        average_speedup=avg_speedup,
    )

    add_benchmark_record(resp.model_dump())
    return resp
