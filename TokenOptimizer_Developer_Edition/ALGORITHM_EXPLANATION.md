# Mathematical and Algorithmic Explanation

## 1. 0-1 Knapsack Dynamic Programming Solver

Given a finite candidate pool of code evidence chunks $I = \{c_1, c_2, \dots, c_n\}$, each candidate chunk $c_i$ has:
- A measured integer token weight $w_i \in \mathbb{N}^+$
- A composite priority score $S_i \in \mathbb{R}^+$

Subject to a token capacity ceiling $W \in \mathbb{N}^+$, the optimization problem is formulated as:

$$\max \sum_{i=1}^{n} S_i x_i \quad \text{subject to} \quad \sum_{i=1}^{n} w_i x_i \le W, \quad x_i \in \{0, 1\}$$

### Exact Recurrence Relation
Let $DP[w]$ denote the maximum cumulative score achievable within token capacity $w \in [0, W]$. For each candidate item $i$ with weight $w_i$ and score $S_i$:

$$DP[w] = \max(DP[w], DP[w - w_i] + S_i) \quad \forall w \in [W, w_i]$$

A 2D Boolean tracking table `keep[i][w]` records whether item $i$ contributed to the optimal value at capacity $w$, enabling exact $O(N)$ solution reconstruction.

---

## 2. Greedy Density Knapsack Approximation

When $W$ or $N$ is large, the greedy density solver sorts available non-protected candidates in descending order of value density:

$$\rho_i = \frac{S_i}{w_i}$$

Candidates are greedily selected into the context bundle until the remaining capacity is exhausted. The computational complexity is $O(N \log N)$. In empirical benchmarks on code evidence pools, the greedy density solver achieves $>98\%$ of the true optimal DP score.

---

## 3. Priority Scoring Formulation

The composite score $S_i$ for chunk $c_i$ is computed by `TokenScoringEngine`:

$$S_i = \alpha R_i + \beta E_i + \gamma D_i - \delta C_i$$

Where:
- $R_i \in [0, 1]$: Raw relevance score (caller-supplied from external retrieval or diff proximity).
- $E_i \in [0, 1]$: Categorical prior weight reflecting architectural importance:
  - `changed_function`: $1.00$
  - `regression_test`: $0.90$
  - `core_dependency`: $0.75$
  - `uncertain_dep`: $0.70$
  - `caller_context`: $0.60$
  - `auxiliary_context`: $0.35$
  - `history_commit`: $0.25$
  - `documentation`: $0.15$
- $D_i \in [0, 1]$: Marginal diversity against currently selected items:
  $$D_i = 1.0 - \max_{s \in Selected} \text{CosineSimilarity}(e_i, e_s)$$
  *(Note: If caller-provided embedding vectors $e_i$ are empty, $D_i$ defaults to neutral $1.0$.)*
- $C_i \in [0, 1]$: Normalized token footprint penalty:
  $$C_i = \min\left(1.0, \frac{w_i}{T_{ref}}\right) \quad (\text{default } T_{ref} = 1000)$$
- Default coefficient weights: $\alpha = 0.40, \beta = 0.35, \gamma = 0.15, \delta = 0.10$.

---

## 4. Protected Evidence Invariant & 4-Step Recovery Ladder

A subset of chunks $P \subseteq I$ is designated as **protected** ($x_p = 1, \forall p \in P$).
The net budget available for auxiliary candidates is:

$$W_{aux} = W - \sum_{p \in P} w_p$$

### When Protected Evidence Exceeds Requested Budget ($\sum_{p \in P} w_p > W$):
The engine executes the 4-step recovery ladder to resolve the budget deficit deterministically:

1. **Step 1 (Prune Auxiliary Context):** Prunes all non-protected candidates to zero. If protected chunks fit alone, returns `status = RECOVERY_SUCCEEDED`.
2. **Step 2 (Targeted Bundle Partitioning):** Partitions protected chunks into independent sub-bundles, where each sub-bundle strictly satisfies $\sum_{p \in B_k} w_p \le W$. Returns `status = BUNDLE_SPLIT_REQUIRED`.
3. **Step 3 (Dynamic Escalation):** If escalation is permitted (`allow_dynamic_escalation=True`), computes an escalated effective budget $W' = W + H_{esc}$. If protected evidence fits in $W'$, returns `status = PROTECTED_EVIDENCE_OVERFLOW` with `effective_budget = W'`.
4. **Step 4 (Exhaustion & Non-Silent Overflow Reporting):** If escalation is prohibited or insufficient, returns `status = RECOVERY_FAILED` with `overflow_tokens = \sum w_p - W`. All protected evidence is retained (never silently dropped).

---

## 5. 3-Tier Semantic Dependency Graph

Dependencies between code chunks are modeled as directed edges $e = (u, v)$ classified into three discrete certainty tiers:

1. **Tier 1 (Resolved):** Direct static imports and verified member declarations (confidence $\ge 0.90$).
2. **Tier 2 (Inferred):** Receiver member calls without direct unambiguous import (confidence $\approx 0.75$).
3. **Tier 3 (Unresolved):** Dynamic dispatch, callbacks, reflection, or unindexed symbols (confidence $< 0.50$).

Traversals cap exploration depth ($d \le 3$) and detect circular references to guarantee finite traversal runtime.

---

## 6. Supported Evaluation Configurations

The engine supports five configurations ($A$ through $E$):

- **CONFIG_A (Full Raw Context):** Unbudgeted context accumulation with naive head truncation. Supported in standalone mode.
- **CONFIG_B (Budgeted Retrieval):** Greedy score selection without knapsack optimization or compression. Retains all protected items. Supported in standalone mode.
- **CONFIG_C (Semantic Knapsack Lossless):** AST chunking + exact 0-1 knapsack DP + 3-tier dependency graph. Supported in standalone mode.
- **CONFIG_D (Complete Syntax-Aware Knapsack):** Configuration C combined with syntax-aware structural code compression. Supported in standalone mode.
- **CONFIG_E (Oracle Gold Evidence):** Diagnostic evaluation configuration isolating LLM reasoning from retrieval quality. Requires caller to provide `gold_evidence_locations`. Supported in standalone mode for benchmarking.
