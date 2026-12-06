export interface DoctorComponent {
  name: string;
  status: string;
  details: string;
  is_ok: boolean;
}

export interface SystemDiagnostics {
  package_name: string;
  package_version: string;
  python_version: string;
  operating_system: string;
  machine: string;
  components: DoctorComponent[];
  is_healthy: boolean;
  last_test_run?: any;
  recent_experiments_count: number;
  recent_benchmarks_count: number;
}

export interface ChunkMetadata {
  chunk_id: string;
  file_path: string;
  symbol_name: string;
  tokens: number;
  category: string;
  is_protected: boolean;
  score: number;
  content: string;
  provenance?: Record<string, any>;
  compression_info?: Record<string, any>;
}

export interface OptimizeResponse {
  experiment_id: string;
  timestamp: string;
  package_version: string;
  status: string;
  is_compliant: boolean;
  requested_budget: number;
  effective_budget: number;
  original_tokens: number;
  retained_tokens: number;
  token_savings: number;
  compression_pct: number;
  overflow_tokens: number;
  runtime_ms: number;
  selected_chunks: ChunkMetadata[];
  excluded_chunks: ChunkMetadata[];
  serialized_markdown: string;
  recovery_action?: string;
  message: string;
}

export interface TestResultItem {
  test_id: string;
  name: string;
  suite: string;
  status: string;
  duration_s: number;
  message?: string;
}

export interface RunTestsResponse {
  timestamp: string;
  total_collected: number;
  passed: number;
  failed: number;
  skipped: number;
  deselected: number;
  duration_seconds: number;
  tests: TestResultItem[];
  stdout: string;
  stderr: string;
  command: string;
  all_passed: boolean;
}

export interface BenchmarkComparisonItem {
  budget: number;
  dp_items: number;
  dp_tokens: number;
  dp_score: number;
  dp_runtime_ms: number;
  greedy_items: number;
  greedy_tokens: number;
  greedy_score: number;
  greedy_runtime_ms: number;
  optimality_ratio: number;
}

export interface BenchmarkResponse {
  timestamp: string;
  benchmark_type: string;
  dataset_name: string;
  item_count: number;
  comparisons: BenchmarkComparisonItem[];
  average_optimality_ratio: number;
  average_speedup: number;
}

export interface CustomTestCase {
  case_id: string;
  title: string;
  description: string;
  language: string;
  source_code: string;
  patch_diff: string;
  token_budget: number;
  config: string;
  expected_status: string;
  expected_max_tokens?: number;
  created_at: string;
  last_run_result?: {
    executed_at: string;
    passed: boolean;
    actual_status: string;
    retained_tokens: number;
    original_tokens: number;
    overflow_tokens: number;
    runtime_ms: number;
  };
}
