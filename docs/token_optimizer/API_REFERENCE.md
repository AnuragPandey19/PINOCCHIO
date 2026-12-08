# API Reference

## Class: `TokenOptimizer`

Main entry point facade for standalone optimization operations.

```python
from token_optimizer import TokenOptimizer

optimizer = TokenOptimizer(
    default_budget=2000,
    default_config=OptimizerConfiguration.CONFIG_C,
)
```

### Methods

#### `optimize_files(...) -> PipelineOptimizationResult`
Optimizes a multi-file repository snapshot within a token budget.

- **Parameters:**
  - `repo_files: Dict[str, str]`: Mapping of file path to source text.
  - `patch_diff: str`: Unified diff for anchoring protected elements.
  - `token_budget: Optional[int]`: Budget ceiling. Defaults to `default_budget`.
  - `config: Optional[OptimizerConfiguration]`: Optimization configuration (CONFIG_A, B, C, D).
  - `language: Optional[str]`: Optional language tag override.
  - `issue_text: str`: Associated issue or problem statement.
  - `instance_id: str`: Identification tag.
- **Returns:** `PipelineOptimizationResult` with retained chunks, token usage, and formatted markdown.

#### `optimize_chunks(...) -> OptimizationOutcome`
Solves 0-1 knapsack selection over pre-extracted chunks. Returns an `OptimizationOutcome` instance which can also be unpacked as a 3-tuple `(selected_chunks, total_tokens, total_score)` for backwards compatibility.

- **Parameters:**
  - `chunks: List[ScoredChunk]`: Scored items to select from.
  - `token_budget: int`: Token limit.
  - `use_compression: bool`: Whether to compress auxiliary chunks.
  - `language: Optional[str]`: Parser language for compression.
- **Returns:** `OptimizationOutcome` object.

---

## Dataclass: `OptimizationOutcome`

Structured result container returned by `optimize_chunks`:

- `selected_chunks: List[ScoredChunk]`: Ordered list of chosen context chunks.
- `total_retained_tokens: int`: Sum of tokens across selected chunks.
- `total_priority_score: float`: Cumulative optimization score.
- `status: OptimizationStatus`: Final status enum:
  - `OptimizationStatus.SUCCESS_WITHIN_BUDGET`: Fits within requested ceiling.
  - `OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW`: Protected items exceed ceiling; none dropped.
  - `OptimizationStatus.RECOVERY_SUCCEEDED`: Recovered within budget via ladder.
  - `OptimizationStatus.RECOVERY_FAILED`: Recovery exhausted; protected items preserved.
  - `OptimizationStatus.BUNDLE_SPLIT_REQUIRED`: Partitioned into multiple sub-bundles.
- `overflow_tokens: int`: Exact token count exceeding budget (`total_retained_tokens - token_budget`), or 0.
- `requested_budget: int`: Original budget ceiling passed to optimizer.
- `effective_budget: int`: Effective budget ceiling after any dynamic recovery escalation.
- `is_compliant: bool`: True if and only if `total_retained_tokens <= effective_budget`.
- `recovery_action: Optional[RecoveryAction]`: Recovery step applied, if any.
- `sub_bundles: Optional[List[List[ScoredChunk]]]`: Sub-bundles when bundle splitting occurred.

---

## Dataclass: `ScoredChunk`

Represents an individual unit of context candidate for selection.

- `chunk_id: str`: Unique identifier.
- `content: str`: Source text snippet.
- `tokens: int`: Token weight.
- `category: str`: Contextual classification (e.g. `patch_target`, `caller`, `callee`).
- `is_protected: bool`: When True, chunk cannot be dropped by the solver.
- `score: float`: Priority relevance score.
