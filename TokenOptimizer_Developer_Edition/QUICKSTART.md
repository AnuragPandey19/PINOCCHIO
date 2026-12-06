# Quickstart Guide — Token Optimizer Developer Testing Edition

Get up and running with Token Optimizer in 3 minutes.

---

## 1. Quick Installation

Extract `TokenOptimizer_Developer_Edition_v2.1.zip` and install into your environment:

```bash
cd TokenOptimizer_Developer_Edition

# Minimal install (Standard library only, 0 dependencies)
pip install -e .

# Complete install (Includes Web UI, fast tokenizer, multi-language parsers)
pip install -e ".[full]"
```

---

## 2. Launch the 10-Screen Developer Web UI

```bash
token-optimizer ui
```
Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser to access the interactive dashboard, playground, budget experiment sweeps, test center, and benchmark lab.

---

## 3. Verify Health with the Doctor

```bash
token-optimizer doctor
```
Verifies Python version, standard library modules, Tree-Sitter grammars, and optimizer facade initialization.

---

## 4. Run Optimization from Python

```python
from token_optimizer import TokenOptimizer, ScoredChunk, OptimizationStatus

optimizer = TokenOptimizer(default_budget=500)

chunks = [
    ScoredChunk("core_patch", "def fix(): return True", tokens=40, is_protected=True, score=10.0),
    ScoredChunk("caller", "def compute(): return fix()", tokens=60, is_protected=False, score=8.0),
    ScoredChunk("doc", "'''Documentation and notes.'''", tokens=100, is_protected=False, score=2.0),
]

outcome = optimizer.optimize_chunks(chunks, token_budget=80)

print(f"Status: {outcome.status}")
print(f"Retained tokens: {outcome.total_retained_tokens} (budget: 80)")
for c in outcome.selected_chunks:
    print(f" - [{c.chunk_id}] protected={c.is_protected} tokens={c.tokens}")
```

---

## 5. Run the Test Suite

```bash
token-optimizer test
```
Executes all 48 unit, integration, regression, and stress tests.
