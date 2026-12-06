# Benchmark Methodology

## 1. Tokenizer & Offline Behavior
- Uses `tiktoken` (`cl100k_base`) via `token_optimizer.utils.tokenizer.count_tokens` when `cl100k_base` is cached locally.
- On a fresh air-gapped installation without a pre-populated `tiktoken` cache, `tiktoken.get_encoding("cl100k_base")` cannot download the BPE file, so `count_tokens()` falls back to a deterministic character/word hybrid heuristic (`max(1, math.ceil((words * 0.7) + (chars * 0.15)))`). Exact BPE token accounting therefore requires `cl100k_base` to be cached in advance or fetched once with network access.

## 2. Measurement Boundaries
- `raw_repo_file_tokens`: Token count of the raw repository source files before chunking or serialization.
- `config_c_serialized_retained_tokens`: Token count of the serialized retained-context output under `OptimizerConfiguration.CONFIG_C` (compression disabled).
- `config_d_serialized_retained_tokens`: Token count of the serialized retained-context output under `OptimizerConfiguration.CONFIG_D` (syntax-aware compression enabled).
- **Important:** Raw repository files and serialized retained-context outputs have **different measurement boundaries** (serialized output includes context formatting headers). Therefore, `serialized_vs_raw_repo_token_delta` (`config_d_serialized_retained_tokens - raw_repo_file_tokens`) is reported separately and is **not** labeled as directly comparable savings.
- `compression_serialized_tokens_saved` (`config_c_serialized_retained_tokens - config_d_serialized_retained_tokens`) compares equivalent serialized boundaries and preserves negative values (context expansion) without `max(0, ...)` clamping.

## 3. Timing & Runtime Metadata
- `CONFIG_C` and `CONFIG_D` are executed and timed independently (`config_c_time_ms`, `config_d_time_ms`).
- `PipelineOptimizationResult` does not expose `solver_algorithm` or `fallback_used` on `compression_records`; therefore `solver_algorithm` and `fallback_cases` are reported as `"unavailable"` rather than hardcoded.

## 4. Exact vs. Greedy Comparison
- `examples/run_benchmark_and_demos.py` (Demo 1) compares `solve_knapsack_with_protected_set(..., policy=OptimizationPolicy(solver_mode="exact"))` against `solve_greedy_density_knapsack` on a 4-chunk counterexample (`budget = 100`: Exact `190.0` vs Greedy `165.0`).
- Benchmark fixtures are small synthetic academic scenarios (3 files across Python, Java, JavaScript) and are not claimed to be statistically representative of large industrial repositories.
