# Token Optimizer Architecture

## 1. System Pipeline Overview

```mermaid
flowchart TD
    A["Raw Source Code / Repository Files"] --> B["ParserRegistry (Language Auto-Detection)"]
    B --> C1["PythonASTAdapter (Stdlib ast)"]
    B -. Lazy On Demand .-> C2["Tree-Sitter Adapters (Java, JS, TS, C, C++)"]
    C1 & C2 --> D["AST Symbol & Chunk Extraction"]
    D --> E["Semantic Dependency Engine (3-Tier Graph Traversal)"]
    E --> F["TokenScoringEngine (Category Priors + Diversity + Normalized Cost)"]
    F --> G["0-1 Knapsack DP Solver (Exact Capacity: W)"]
    G --> H{"Protected Evidence Exceeds Budget?"}
    H -- No --> I["Selected Context Bundle"]
    H -- Yes --> J["4-Step Protected Recovery Ladder"]
    J --> K{"Recovery Outcome"}
    K -- Succeeded --> I
    K -- Split Bundles --> L["Partitioned Sub-Bundles"]
    K -- Overflow / Escalated --> M["Structured Non-Silent Overflow Result"]
    I --> N["Syntax-Aware Compressor (Config D)"]
    N --> O["Markdown Context Serialization"]
    O --> P["BaseDownstreamVerifier Adapter (Optional Extension)"]
```

## 2. Core Subsystems

### 2.1 Adapters (`token_optimizer.adapters`)
- **`PythonASTAdapter`:** Pure Python implementation using the standard library `ast` module. Always available without external dependencies.
- **Tree-Sitter Adapters (`JavaASTAdapter`, `JavaScriptASTAdapter`, `TypeScriptASTAdapter`, `CPPASTAdapter`):** Loaded lazily only when requested. If Tree-Sitter or specific language grammars are missing, raises an explicit `GrammarUnavailableError`.
- **`ParserRegistry`:** Dispatches parsing requests based on file extensions, shebangs, and content heuristics. Supports `is_language_available(lang)`.

### 2.2 Algorithms (`token_optimizer.algorithms`)
- **`solve_exact_01_knapsack`:** Dynamic programming solver guaranteeing mathematically optimal item selection within integer token constraints.
- **`solve_greedy_density_knapsack`:** High-throughput $O(N \log N)$ approximation for large item counts.
- **`execute_protected_recovery_sequence`:** 4-step recovery ladder enforcing that protected evidence (modified patch diffs, essential contracts) is never silently dropped.
- **`SyntaxAwareCompressor`:** AST-guided code compression that preserves declarations, type signatures, docstrings, and guard assertions while eliding unreferenced bodies.
- **`MultiHopDependencyGraph`:** Directed dependency graph with 3 certainty tiers (Resolved, Inferred, Unresolved) and cycle detection.

### 2.3 Standalone Facade (`token_optimizer.optimizer`)
- **`TokenOptimizer`:** Unified entry point providing `optimize_files(...)`, `optimize_chunks(...)`, `compress_code(...)`, and `parse_file(...)`.
- **`OptimizationOutcome`:** Structured return type distinguishing `SUCCESS_WITHIN_BUDGET`, `PROTECTED_EVIDENCE_OVERFLOW`, `RECOVERY_SUCCEEDED`, `RECOVERY_FAILED`, and `BUNDLE_SPLIT_REQUIRED`.

### 2.4 Integration Adapter (`token_optimizer.integration`)
- **`BaseDownstreamVerifier`:** Abstract integration interface for connecting the optimizer to external LLM evaluation harnesses, verification juries, or decision policies.
- **`TokenOptimizerPipelineConnector`:** Bridges multi-file repository snapshots into formatted markdown context bundles.
