export interface Project {
  id: string;
  name: string;
  description: string;
  repository_id?: string | null;
  tags?: string[];
  created_at: string;
  updated_at: string;
}

export interface Repository {
  id: string;
  name: string;
  source_type: string;
  file_count: number;
  total_bytes: number;
  languages: Record<string, number>;
  files_manifest: string[];
  created_at: string;
}

export interface RepositoryTreeItem {
  path: string;
  name: string;
  type: 'file' | 'directory';
  size: number;
}

export interface RepositoryFileContent {
  repository_id: string;
  path: string;
  content: string;
  size: number;
  language: string;
}

export interface AssessmentSummary {
  id: string;
  project_id?: string | null;
  repository_id?: string | null;
  title: string;
  status: string; // PENDING, RUNNING, COMPLETED, FAILED, CANCELLED
  verdict?: 'ACCEPT' | 'REJECT' | 'ABSTAIN' | null;
  confidence: number;
  created_at: string;
  duration_ms: number;
}

export interface PipelineStageRecord {
  name: string;
  status: string;
  duration_ms: number;
  inputs: Record<string, any>;
  outputs: Record<string, any>;
  metrics: Record<string, any>;
  error?: string | null;
}

export interface ExecutionTrace {
  assessment_id: string;
  stages: PipelineStageRecord[];
  logs: string[];
  current_stage: string;
  updated_at: string;
}

export interface EvidenceItem {
  id: number;
  assessment_id: string;
  chunk_id: string;
  file_path: string;
  symbol_name: string;
  start_line: number;
  end_line: number;
  content: string;
  category: string;
  evidence_type?: string;
  score: number;
  is_protected: boolean;
  tokens: number;
}

export interface TokenMetrics {
  assessment_id: string;
  raw_tokens: number;
  retained_tokens: number;
  reduction_pct: number;
  budget: number;
  budget_allocated?: number;
  budget_exceeded: boolean;
  protected_chunks: number;
}

export interface ClaimItem {
  text: string;
  evidence_refs: string[];
}

export interface JuryOpinion {
  id: number;
  assessment_id: string;
  role: string;
  verdict_signal: 'SUPPORT' | 'OPPOSE' | 'UNCERTAIN';
  confidence: number;
  reasoning_summary: string;
  claims: ClaimItem[];
  evidence_refs: string[];
}

export interface VerdictDetail {
  assessment_id: string;
  verdict: 'ACCEPT' | 'REJECT' | 'ABSTAIN';
  confidence: number;
  p_correct: number;
  explanation: string;
  structural_triggers_fired: boolean;
  opinions: JuryOpinion[];
  token_metrics?: TokenMetrics | null;
  duration_ms: number;
  patch_hash: string;
}

export interface DashboardSummary {
  total_assessments: number;
  accept_count: number;
  reject_count: number;
  abstain_count: number;
  project_count: number;
  repository_count: number;
  avg_confidence: number;
  avg_duration_ms: number;
  avg_tokens: number;
  recent_assessments: Array<{
    id: string;
    title: string;
    status: string;
    verdict?: string | null;
    confidence: number;
    created_at: string;
    duration_ms: number;
  }>;
}

export interface BenchmarkInstance {
  instance_id: string;
  defect_cluster_id: string;
  dataset_source: string;
  dataset?: string;
  bug_report_ref: string;
  language: string;
  patch_token_count_cl100k: number;
  canonical_test_commands: string[];
}

export interface BenchmarkCohortResponse {
  manifest_id: string;
  total_instances: number;
  instances: BenchmarkInstance[];
}

export interface ReleaseIdentity {
  application_version: string;
  semver: string;
  release_tag: string;
  git_commit_sha: string;
  build_timestamp_utc: string;
  database_schema_version: string;
  api_version: string;
  manifest_anchor_identifier: string;
}

export interface SystemHealth {
  status: string;
  version: string;
  release_identity?: ReleaseIdentity;
  python_version: string;
  platform: string;
  database: {
    path: string;
    size_bytes: number;
    connected: boolean;
    wal_mode: boolean;
  };
  llm_providers: Record<string, boolean>;
  uptime_seconds: number;
  system_resources: {
    cpu_percent: number;
    memory_rss_mb: number;
    active_threads: number;
  };
  execution_counts: {
    total_assessments: number;
    total_projects: number;
    total_repositories: number;
  };
}

export interface SystemSettings {
  default_token_budget: number;
  default_optimizer_config: string;
  decision_threshold_accept: number;
  decision_threshold_reject: number;
  active_model_provider: string;
  auto_run_adversarial_tests: boolean;
  theme: string;
  max_evidence_items: number;
}
