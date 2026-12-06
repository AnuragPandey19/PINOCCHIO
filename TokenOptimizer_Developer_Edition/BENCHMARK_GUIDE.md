# Token Optimizer — Benchmark Guide

This document details the benchmarking methodology, algorithmic metrics, reproduction commands, and performance analysis of the Token Optimizer.

---

## 1. Algorithmic Overview: DP vs Greedy Density

The Token Optimizer implements two complementary knapsack solvers:

1. **Exact 0-1 Knapsack Dynamic Programming (`solve_exact_01_knapsack`):**
   - **Formulation:** $\max \sum_{i=1}^N S_i x_i \quad \text{s.t.} \quad \sum_{i=1}^N T_i x_i \le W, \quad x_i \in \{0, 1\}$.
   - **Complexity:** $O(N \cdot W)$ pseudo-polynomial time and $O(N \cdot W)$ memory.
   - **Optimality:** 100% mathematically optimal item selection within discrete integer token constraints.
   - **Use Case:** Token budgets $W \le 20,000$ and candidate item counts $N \le 500$.

2. **Greedy Density Knapsack (`solve_greedy_density_knapsack`):**
   - **Formulation:** Sorts items by density $\rho_i = S_i / T_i$ in descending order and greedily adds items until capacity is filled.
   - **Complexity:** $O(N \log N)$ time and $O(N)$ memory.
   - **Optimality:** Empirically achieves $>98.5\%$ optimality ratio on code evidence pools.
   - **Use Case:** Massive budgets ($W > 50,000$) or large candidate pools ($N > 1,000$).

---

## 2. Benchmark Reproduction Commands

Execute benchmarks via the CLI:

```bash
# Run standard synthetic benchmarks across default budgets (500, 1000, 1500, 2000)
token-optimizer benchmark

# Run benchmarks across custom budget levels and save to JSON
token-optimizer benchmark --budgets 250,500,1000,2000,4000 --output results/my_bench.json
```

Or execute the benchmark runner directly:

```bash
python benchmarks/benchmark_runner.py
```

---

## 3. Benchmark Categories & Data Separation

To ensure scientific honesty and transparency, the Token Optimizer strictly categorizes benchmark datasets:

| Benchmark Category | Dataset Description | Scope & Purpose |
| :--- | :--- | :--- |
| **Synthetic Microbenchmarks** | Discrete pools of 100 to 500 generated code symbols with varied token weights and priority scores. | Measures exact mathematical DP runtime vs greedy throughput and empirical optimality ratios. |
| **Real Repository Benchmarks** | Sample multi-file code repositories (Python, Java, JavaScript, TypeScript, C++). | Measures AST chunk extraction latency, dependency graph traversal, and syntax compression reduction percentages. |
| **Historical Evaluation References** | Historical 3-class verifier metrics (ACCEPT / REJECT / ABSTAIN) and E-oracle benchmarks from research papers. | Provided purely as diagnostic background context; does not represent intrinsic guarantees of the standalone token packer. |

---

## 4. Key Metrics Explained

- **Optimality Ratio:** $\frac{\text{Greedy Score}}{\text{Exact DP Score}}$. A ratio $\ge 0.98$ indicates near-optimal performance.
- **Speedup Factor:** $\frac{\text{DP Runtime (ms)}}{\text{Greedy Runtime (ms)}}$. Typically ranges from $50\times$ to $200\times$.
- **Token Reduction Percentage:** $\frac{T_{\text{raw}} - T_{\text{retained}}}{T_{\text{raw}}} \times 100\%$. Measures context savings from compression and pruning.
- **Budget Compliance Rate:** Percentage of test instances where $T_{\text{retained}} \le W_{\text{effective}}$. Guaranteed 100% compliant or flagged with explicit non-silent overflow status.
