# Token Optimizer — Developer Testing Edition

A standalone, deterministic 0-1 Knapsack context packing engine, syntax-aware code compressor, and interactive developer testing platform designed for LLM code evaluation and reasoning pipelines.

---

## Key Features

- **Pure Python Core:** Standard library implementation (`ast`, `math`, `dataclasses`, `enum`, `re`). Zero mandatory dependencies.
- **Exact Knapsack Optimization:** 0-1 Dynamic Programming solver maximizing information density under strict token budget ceilings.
- **Non-Silent Budget Enforcement:** Explicitly tracks budget compliance and protected evidence overflow with structured outcome states (`SUCCESS_WITHIN_BUDGET`, `PROTECTED_EVIDENCE_OVERFLOW`, `RECOVERY_SUCCEEDED`, `RECOVERY_FAILED`, `BUNDLE_SPLIT_REQUIRED`).
- **4-Step Protected Recovery Ladder:** Guarantees critical patch hunks and essential dependencies are never silently truncated.
- **Syntax-Aware Code Compression:** Preserves function declarations, type annotations, docstrings, and guard assertions while eliding unreferenced bodies. Rejects compression if it increases tokens.
- **Optional Multi-Language Tree-Sitter:** Lazy grammar loading for Java, JavaScript, TypeScript, C, and C++ with explicit `GrammarUnavailableError` when uninstalled.
- **10-Screen Developer Testing Web UI:** Complete local web application for playground experimentation, budget sweeps, evidence exploration, automated testing, benchmarking, custom test case building, and report exporting.
- **Full CLI Suite:** Independent terminal tool (`token-optimizer --version`, `doctor`, `optimize`, `test`, `benchmark`, `report`, `ui`).
- **20 Redistributable Test Cases:** Packaged in `test_datasets/` covering language parsing, dependency traversal, budget overflow, and edge cases.

---

## Installation

### Minimal (Standard Library Only)
```bash
pip install -e .
```

### Complete Installation (Multi-Language Tree-Sitter + Fast Tokenizer + Web UI)
```bash
pip install -e ".[full]"
```

---

## Quickstart: Python API

```python
from token_optimizer import TokenOptimizer, ScoredChunk, OptimizationStatus

optimizer = TokenOptimizer(default_budget=500)

chunks = [
    ScoredChunk("core_patch", "def fix_calculation(a, b): return a / b", tokens=60, category="patch", is_protected=True, score=10.0),
    ScoredChunk("caller", "def compute(): return fix_calculation(10, 2)", tokens=80, category="caller", is_protected=False, score=7.0),
    ScoredChunk("aux_doc", "'''Documentation and notes.'''", tokens=120, category="doc", is_protected=False, score=2.0),
]

outcome = optimizer.optimize_chunks(chunks, token_budget=100)

print(f"Status: {outcome.status}")
print(f"Retained tokens: {outcome.total_retained_tokens} (budget: 100)")
print(f"Overflow: {outcome.overflow_tokens}")
for chunk in outcome.selected_chunks:
    print(f" - [{chunk.chunk_id}] protected={chunk.is_protected} tokens={chunk.tokens}")
```

---

## Quickstart: Command-Line Interface (CLI)

```bash
# Check version and platform
token-optimizer --version

# Run deep environment diagnostics
token-optimizer doctor

# Optimize code file within a token budget
token-optimizer optimize --input examples/basic_usage.py --budget 300 --output results/output.json

# Execute automated test suite
token-optimizer test

# Run algorithmic Knapsack DP vs Greedy benchmarks
token-optimizer benchmark --budgets 500,1000,2000

# Launch interactive 10-screen testing interface
token-optimizer ui --port 8000
```

---

## The 10-Screen Developer Testing Interface

Start the local web platform with:

```bash
token-optimizer ui
```

Then navigate to `http://127.0.0.1:8000` to access:
1. **Dashboard:** System health, doctor diagnostics, and execution statistics.
2. **Input Playground:** Paste code snippets, upload single/multiple files, or import ZIP repositories with built-in path-traversal sanitization.
3. **Token Budget Experiment:** Run live budget allocation sweeps across 100 to 4,000 tokens and CONFIG_A through CONFIG_E.
4. **Evidence Explorer:** Filterable chunk inspector with relevance scores, token weights, and compression metrics.
5. **Before/After Comparison:** Dual-pane comparison of raw vs packed context.
6. **Automated Test Center:** Execute unit, integration, recovery, parser, and stress test suites.
7. **Benchmark Lab:** Compare Knapsack DP against Greedy Density with interactive performance tables.
8. **Custom Test Case Builder:** Create, persist, and run custom test cases with expected status assertions.
9. **Experiment History:** Audit trail of previous runs stored in local JSON.
10. **Report Export:** Export reports to Markdown, HTML, CSV, or JSON.

---

## Running the Automated Test Suite

```bash
pytest tests/ -v --strict-markers
```
*48 collected, 48 passed, 0 failed, 0 errors in ~2.0s.*
