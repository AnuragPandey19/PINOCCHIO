# Module: Syntax-Aware Compression & Parser Registry

- **Files:**
  - `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/syntax_aware_compressor.py`
  - `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/parser_registry.py`
- **Core Entrypoints:** `syntax_aware_compress_evaluated()`, `SyntaxAwareCompressor`
- **Language Support:** Python (`ast` + `tokenize`), plus independent Tree-Sitter initialization for JavaScript, TypeScript, TSX, Java, C, and C++.
- **Safety Guarantees:**
  - Phase 3.1: Protects control-flow, returns, exceptions, assertions, yields, guards, nested definitions, and augmented assignments.
  - Phase 3.2 / 3.2.1: Removes redundant blank lines and demonstrably non-essential comments while preserving JS/TS ASI line terminators and C/C++/JS token boundaries.
  - Phase 3.3 / 3.3.1: Deterministic language resolution; missing grammars affect only their own language; unknown languages, syntax errors, or parser exceptions fall back to original source.
