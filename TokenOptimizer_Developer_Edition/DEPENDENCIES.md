# Dependencies & Requirements Specification

## 1. Python Environment Compatibility
- **Minimum Supported Python Version:** Python 3.9
- **Tested & Verified Versions:** Python 3.9, 3.10, 3.11, 3.12, 3.13, 3.14

## 2. Core Dependencies (Minimal Installation)
The core `token_optimizer` package has **ZERO mandatory external dependencies**.
All essential algorithms, solvers, and structures execute exclusively using the Python Standard Library:

- `ast`: Native Python syntax tree parsing, symbol extraction, and scoped alpha-equivalence normalization.
- `dataclasses`: Lightweight structured data containers.
- `enum`: Strongly typed configuration modes, recovery actions, and completion statuses.
- `math`: Mathematical utility functions for knapsack bounds and vector norms.
- `re`: Regular expressions for boundary detection and heuristic token counting.
- `typing`: Static type annotations and protocols.
- `pathlib`: Cross-platform file path resolution.

## 3. Optional Dependencies & Extras

### `[treesitter]` — Multi-Language AST Parsing
Required only if AST parsing and structural decomposition for non-Python languages is desired:
- `tree-sitter >= 0.21.0, < 0.24.0`
- `tree-sitter-c >= 0.21.0`
- `tree-sitter-cpp >= 0.21.0`
- `tree-sitter-java >= 0.21.0`
- `tree-sitter-javascript >= 0.21.0`
- `tree-sitter-typescript >= 0.21.0`

*Graceful Degradation:*
When Tree-Sitter grammars are not installed, `token_optimizer` imports without errors. Python AST parsing continues to function natively. Requesting a non-Python AST parser raises an explicit `GrammarUnavailableError` detailing the missing package. Syntax-aware compression falls back to lossless verbatim retention for non-Python files.

### `[tokenizer]` — Fast Tokenization
- `tiktoken >= 0.5.0`

*Graceful Degradation:*
When `tiktoken` is not installed, the tokenizer falls back to a deterministic, calibrated character-and-word regex heuristic (~3.7 characters per token) with zero runtime crashes.

### `[dev]` — Testing & Benchmarking
- `pytest >= 7.4.0`
- `pytest-cov >= 4.1.0`

## 4. Installation Commands

```bash
# Minimal installation (Python AST + Exact Knapsack + Recovery Engine)
pip install -e .

# Multi-language parsing support
pip install -e ".[treesitter]"

# Complete installation with all optional features
pip install -e ".[full]"

# Development and testing installation
pip install -e ".[full,dev]"
```
