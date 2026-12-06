"""Benchmark runner measuring Knapsack DP performance and compression efficiency."""

import time
import json
from token_optimizer.algorithms.scoring_and_knapsack import (
    ScoredChunk,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
)
from token_optimizer.algorithms.syntax_aware_compressor import syntax_aware_compress

def run_benchmarks():
    print("Running Knapsack DP vs Greedy benchmarks...")
    
    # Generate synthetic chunk pool
    chunks = [
        ScoredChunk(f"c_{i}", f"content_{i}", tokens=(i * 13) % 200 + 10, category="code", is_protected=False, score=((i * 7) % 100) / 10.0)
        for i in range(100)
    ]
    
    budget = 1500
    
    # 1. DP Solver
    t0 = time.perf_counter()
    dp_selected, dp_dropped, dp_score = solve_exact_01_knapsack(chunks, budget)
    dp_time = (time.perf_counter() - t0) * 1000.0
    
    # 2. Greedy Solver
    t0 = time.perf_counter()
    greedy_selected, greedy_dropped, greedy_score = solve_greedy_density_knapsack(chunks, budget)
    greedy_time = (time.perf_counter() - t0) * 1000.0
    
    results = {
        "item_count": len(chunks),
        "budget": budget,
        "dp": {
            "selected_count": len(dp_selected),
            "score": dp_score,
            "runtime_ms": round(dp_time, 3),
        },
        "greedy": {
            "selected_count": len(greedy_selected),
            "score": greedy_score,
            "runtime_ms": round(greedy_time, 3),
        },
        "optimality_ratio": round(greedy_score / dp_score if dp_score > 0 else 1.0, 4),
    }
    
    print(json.dumps(results, indent=2))
    return results

if __name__ == "__main__":
    run_benchmarks()
