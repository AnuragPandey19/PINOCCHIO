# Known Limitations and Algorithm Boundary Audit

## 1. Audited Feature Status: Implemented vs. Unavailable

| Capability | Status in Standalone Package | Technical Explanation |
| :--- | :--- | :--- |
| **Exact 0-1 Knapsack DP** | **IMPLEMENTED** | $O(N \cdot W)$ 1D DP array with backtrack matrix `keep[i][w]`. |
| **Greedy Density Knapsack** | **IMPLEMENTED** | $O(N \log N)$ density-sorted solver ($S_i / T_i$). |
| **4-Step Protected Recovery** | **IMPLEMENTED** | Explicit ladder: prune non-protected, split bundles, dynamic escalation, conflict halt. |
| **Python AST Parser** | **IMPLEMENTED** | Native `ast` parser; zero external dependencies. |
| **Tree-Sitter Multi-Language AST** | **OPTIONAL** | Java, JS, TS, C, C++ via lazy grammar loaders; raises `GrammarUnavailableError` when uninstalled. |
| **Syntax-Aware Code Compression** | **IMPLEMENTED** | AST-guided signature, guard clause, and docstring preservation. |
| **3-Tier Dependency Graph** | **IMPLEMENTED** | Graph traversal with cycle detection, depth limits, and tier discounts. |
| **AST Alpha-Equivalence Dedup** | **IMPLEMENTED** | Python local variable normalization and AST structural dump comparison. |
| **Marginal Diversity Scoring** | **CONDITIONAL** | Computes cosine similarity penalty **only if** caller provides chunk embeddings. |
| **Internal Embedding Generator** | **NOT IMPLEMENTED** | Standalone package contains no vector models (OpenAI, SentenceTransformers, etc.). Chunks default to empty embeddings. |
| **BM25 Lexical Ranking** | **NOT IMPLEMENTED** | No BM25 term frequency / IDF inverted index exists in the package. Prior docs mentioning BM25 were in error. |
| **Jaccard Symbol Similarity** | **NOT IMPLEMENTED** | Deduplication uses AST alpha-equivalence, not Jaccard sets. |

---

## 2. Specific Technical Limitations

### 2.1 Non-Python AST Parsing without Tree-Sitter
If Tree-Sitter or specific language grammar wheels are unavailable for the target platform, AST-level symbol extraction cannot occur for that language. Calling `parse_file(...)` on Java or C++ code without Tree-Sitter installed will raise `GrammarUnavailableError`. The package does not claim regex heuristics are equivalent to AST parsing.

### 2.2 Vector Embeddings and Marginal Diversity
The mathematical formulation $D_i = 1.0 - \max \text{CosineSimilarity}(e_i, e_{sel})$ requires pre-computed vector embeddings on `ScoredChunk.embedding`. If embeddings are not provided by the user, $D_i$ evaluates to neutral $1.0$ (no diversity penalty).

### 2.3 C/C++ Preprocessor Macros
C/C++ Tree-Sitter parsing evaluates code at the syntactic grammar level. Complex conditional preprocessor directives (`#ifdef`, macro-generated identifiers) are captured as unparsed blocks or macro nodes with elevated uncertainty.

### 2.4 Dynamic Python Features
Symbols dynamically added at runtime via `globals()`, `setattr()`, or `importlib` cannot be detected statically by AST inspection and are assigned to Tier 3 (Unresolved).

### 2.5 Memory Scaling for Massive Budgets
The exact 0-1 Knapsack solver allocates a DP table of size $O(N \cdot W)$. When $W > 50,000$ tokens and $N > 1,000$ chunks, callers should use the $O(N \log N)$ greedy density solver to prevent large allocations.
