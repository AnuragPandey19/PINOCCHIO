# PINOCCHIO Evaluation Protocol Specification V2

> **Document Status:** Scientific Evaluation Standard & Benchmarking Methodology  
> **Pre-requisite:** Steps 1–3 Baseline Frozen & Stabilized  
> **Compliance:** Strict compliance with Rule R0.1 (*Never fabricate a result*) and Rule R0.3 (*Never make the agent look better than it is*).

---

## 1. Executive Summary

This protocol governs all future empirical evaluations of PINOCCHIO. It directly resolves the vulnerabilities identified in the research audit by:
1. Replacing miniature and in-vitro evaluations with **repository-level, repository-disjoint benchmarks**.
2. Upgrading the RAG ablation ($N = 3$) to a **standardized gold-retrieval evaluation across multi-file repositories**.
3. Replacing token-only pruning metrics with **downstream task utility and false-negative evidence loss ablations**.
4. Eliminating evaluation contamination through **frozen detectors, repository-disjoint splits, and 95% Wilson confidence intervals**.

---

## 2. Part H: Repository-Level Retrieval Evaluation Protocol

* **Target Sample Size:** Target a repository-disjoint evaluation of sufficient size to estimate retrieval performance with predefined confidence-interval precision (planning target: $N \approx 30-50$ distinct historical defect instances drawn across at least 5 independent repositories, e.g., `requests`, `flask`, `scikit-learn`, `sympy`, `django`).
* **Environment State:** Every repository is checked out at the **exact pre-fix commit** ($C_{\text{base}}$). No post-fix code is visible to the indexer.
* **Gold Evidence Definition:**
  - **Gold Function Evidence ($G_{\text{func}}$):** The set of syntactic functions, methods, and classes modified in the ground-truth human developer commit ($C_{\text{fix}}$).
  - **Gold Test Evidence ($G_{\text{test}}$):** The specific test methods executed by the project test runner that reproduce the defect.
  - **Gold Contract Evidence ($G_{\text{contract}}$):** External interface definitions or parent protocols touched or invoked by the fix (independently annotated with documented rationale).

### 2.2 Evaluated Retrieval Configurations (Ablation Systems)
Every instance is evaluated across 5 standardized retrieval baselines:
1. **Sys-0 (No Retrieval):** Unified diff alone (zero-context baseline).
2. **Sys-1 (BM25 Lexical Alone):** Okapi BM25 ranking over code identifiers and keywords.
3. **Sys-2 (Dense Alone):** `BAAI/bge-small-en-v1.5` dense embeddings indexed in FAISS via inner product similarity.
4. **Sys-3 (RRF Fusion):** Reciprocal Rank Fusion ($k = 60$) combining BM25 and Dense rankings.
5. **Sys-4 (Full Hybrid + Neural Reranker):** RRF candidate retrieval followed by `ms-marco-MiniLM-L-6-v2` cross-encoder reranking.

### 2.3 Retrieval Metrics Reported
For each system, report mean and per-project breakdowns:
* **Recall@1, Recall@3, Recall@5:**
  $$\text{Recall@}K = \frac{|TopK \cap G|}{|G|}$$
* **Precision@1, Precision@3, Precision@5:**
  $$\text{Precision@}K = \frac{|TopK \cap G|}{K}$$
* **Mean Reciprocal Rank (MRR):**
  $$\text{MRR} = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{1}{\text{rank}_i}$$
* **Normalized Discounted Cumulative Gain (nDCG@5):** Evaluates rank-weighted relevance.
* **Token Efficiency:** Ratio of tokens in gold chunks to total retrieved tokens delivered to Step 3.
* **Retrieval Latency (ms):** Index query and reranking duration.

---

## 3. Part I: Context Pruning & Task Utility Ablation Protocol

### 3.1 The Fundamental Pruning Question
> **Scientific Mandate:** It is insufficient to ask: *"Did pruning reduce tokens?"*  
> The mandatory research question is: **"Did pruning reduce tokens WITHOUT removing evidence required for correct downstream verification?"**

### 3.2 Pruning Ablation Matrix (5 Configurations)

| Configuration ID | Pruning Strategy | Invariant Protection | Token Budget | Primary Measured Outcome |
|---|---|---|---|---|
| **P-0** | **No Pruning (Full Context)** | None | Unlimited ($\infty$) | Verification Accuracy Ceiling & Cost Ceiling |
| **P-1** | **Deterministic Priority Pruning** | `is_protected = True` | $B \in \{500, 1500, 4000\}$ | Standard PINOCCHIO Step 3 |
| **P-2** | **Deterministic Unprotected** | None (`is_protected = False`) | $B \in \{500, 1500, 4000\}$ | Invariant necessity ablation |
| **P-3** | **LLM-Assisted Pruning** | `is_protected = True` | $B \in \{500, 1500, 4000\}$ | Semantic pruning vs. heuristic ranking |
| **P-4** | **Naive Character Truncation** | None | $B \in \{500, 1500, 4000\}$ | Baseline: arbitrary context truncation |

### 3.3 Downstream Task Utility Metrics
Evaluated on $N \ge 50$ patches using an identical downstream verification model:
* **Verification Accuracy Delta:** $\Delta_{\text{acc}} = \text{Acc}(P_i) - \text{Acc}(P_0)$.
* **Gold Evidence Retention Rate:** Percentage of $G_{\text{func}}$ and $G_{\text{test}}$ retained in post-pruning context.
* **False-Negative Evidence Loss:** Count of instances where an overfitted patch was correctly identified under $P_0$ (Full Context) but misclassified under $P_i$ due to pruned evidence.
* **Token Reduction Percentage:**
  $$\text{Compression} = \left(1.0 - \frac{\text{Tokens}_{\text{after}}}{\text{Tokens}_{\text{before}}}\right) \times 100\%$$
* **Pruning Execution Latency (ms):** Deterministic ($<1$ ms) vs. LLM-assisted ($>10$ s).

---

## 4. Part K: Benchmark V2 Design (Unbiased Generalization)

### 4.1 Principles for Contamination-Free Evaluation

```text
HISTORICAL DEFECT REPOSITORY UNIVERSE
┌─────────────────────────────────────────────────────────────────────────────┐
│ EXPLORATORY / TRAINING SET (Disjoint Repositories)                          │
│ Repositories: Apache Commons Lang, Commons Math, Defects4J Bears            │
│ Usage: Signal discovery, qualitative failure analysis, heuristic tuning     │
├─────────────────────────────────────────────────────────────────────────────┤
│ CALIBRATION / VALIDATION SET (Disjoint Repositories)                        │
│ Repositories: Jsoup, Jackson-core, Mockito (N = 100)                        │
│ Usage: Platt scaling, Isotonic regression, tau_low / tau_high sweeping      │
├─────────────────────────────────────────────────────────────────────────────┤
│ BENCHMARK V2 TEST SET (Strictly Unseen Disjoint Repositories)               │
│ Repositories: Flink, Camel, Closure, Python TheAlgorithms, SWE-bench (N=200)│
│ Usage: FROZEN DETECTOR EVALUATION ONLY. ZERO TUNING ALLOWED.                │
└─────────────────────────────────────────────────────────────────────────────┘
```

1. **Repository-Disjoint Splitting:** No repository present in the exploratory development set or calibration set may appear in Benchmark V2.
2. **Frozen Architecture & Weights:** All regex patterns, heuristic weights ($w_i$), reranker checkpoints, and decision thresholds ($\tau_{\text{low}}, \tau_{\text{high}}$) must be frozen prior to running Benchmark V2.
3. **Declared Class Balance:** The evaluation dataset must maintain an explicit, reported class balance (e.g., 50% Genuine Developer Fixes, 50% Overfitting APR Patches).
4. **Independent Benchmark Comparison:**
   - **Baseline 0 (Majority Class):** Always predicts majority label.
   - **Baseline 1 (Random Guessing):** Stratified random coin flip.
   - **Baseline 2 (Trivial Heuristic / WPC):** Flag if lines added $\le 2$ or contains `return`.
   - **Baseline 3 (Diff-Only Heuristics):** Current frozen Step 1 static detector.
   - **Baseline 4 (Full PINOCCHIO):** Steps 1–3 + Phase 3 Fusion Engine.

### 4.2 Statistical Significance & Reporting Standards
Point estimates are strictly prohibited. Every reported metric must provide **95% Wilson Score Confidence Intervals**:
$$\hat{p} \pm \frac{z}{1 + \frac{z^2}{n}} \sqrt{\frac{\hat{p}(1-\hat{p})}{n} + \frac{z^2}{4n^2}} \quad (z = 1.96)$$
Per-project breakdowns must accompany all aggregate figures. Any difference between systems must be tested using McNemar's test for paired binary classifications with $p < 0.05$ required for statistical significance claims.
