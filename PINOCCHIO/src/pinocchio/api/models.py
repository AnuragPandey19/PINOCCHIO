"""Pydantic Request and Response Schemas for PINOCCHIO API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# -----------------------------------------------------------------------------
# Project Models
# -----------------------------------------------------------------------------
class ProjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    repository_id: Optional[str] = None
    tags: List[str] = Field(default_factory=list)


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: str
    created_at: str
    updated_at: str
    repository_id: Optional[str] = None
    tags: List[str] = Field(default_factory=list)


# -----------------------------------------------------------------------------
# Repository Models
# -----------------------------------------------------------------------------
class RepositoryResponse(BaseModel):
    id: str
    name: str
    source_type: str
    file_count: int
    total_bytes: int
    languages: Dict[str, int]
    files_manifest: List[str]
    created_at: str


class RepositoryTreeItem(BaseModel):
    path: str
    name: str
    type: str  # "file" or "directory"
    size: int = 0
    language: Optional[str] = None


class RepositoryFileResponse(BaseModel):
    repository_id: str
    path: str
    content: str
    size: int
    language: str


# -----------------------------------------------------------------------------
# Assessment Models
# -----------------------------------------------------------------------------
class AssessmentCreateRequest(BaseModel):
    project_id: Optional[str] = None
    repository_id: Optional[str] = None
    title: Optional[str] = None
    name: Optional[str] = None
    issue_text: Optional[str] = None
    bug_description: Optional[str] = None
    patch_diff: str = Field(..., min_length=5)
    target_file_path: Optional[str] = None
    token_budget: int = Field(default=2000, ge=100, le=16000)
    config_name: Optional[str] = None
    optimizer_config: Optional[str] = None
    ci_status: str = Field(default="UNKNOWN")

    def get_title(self) -> str:
        return self.title or self.name or "Untitled Assessment"

    def get_issue_text(self) -> str:
        return self.issue_text or self.bug_description or ""

    def get_config_name(self) -> str:
        return self.config_name or self.optimizer_config or "C_semantic_knapsack_lossless"


class AssessmentSummaryResponse(BaseModel):
    id: str
    project_id: Optional[str]
    repository_id: Optional[str]
    title: str
    status: str
    verdict: Optional[str]
    confidence: float
    created_at: str
    duration_ms: float


class AssessmentDetailResponse(BaseModel):
    id: str
    project_id: Optional[str]
    repository_id: Optional[str]
    title: str
    issue_text: str
    patch_diff: str
    patch_hash: str
    token_budget: int
    config_name: str
    status: str
    verdict: Optional[str]
    confidence: float
    p_correct: float
    explanation: str
    created_at: str
    started_at: Optional[str]
    completed_at: Optional[str]
    duration_ms: float
    cost_usd: float
    error_message: Optional[str]


# -----------------------------------------------------------------------------
# Execution & Trace Models
# -----------------------------------------------------------------------------
class PipelineStageRecord(BaseModel):
    name: str
    status: str  # "PENDING", "RUNNING", "COMPLETED", "FAILED", "SKIPPED"
    duration_ms: float = 0.0
    inputs: Dict[str, Any] = Field(default_factory=dict)
    outputs: Dict[str, Any] = Field(default_factory=dict)
    metrics: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


class ExecutionTraceResponse(BaseModel):
    assessment_id: str
    stages: List[PipelineStageRecord]
    logs: List[str]
    current_stage: str
    updated_at: str


class EvidenceItemResponse(BaseModel):
    id: int
    assessment_id: str
    chunk_id: str
    file_path: str
    symbol_name: str
    start_line: int
    end_line: int
    content: str
    category: str
    evidence_type: Optional[str] = None
    score: float
    is_protected: bool
    tokens: int

    def __init__(self, **data: Any):
        if "category" in data and "evidence_type" not in data:
            data["evidence_type"] = data["category"]
        elif "evidence_type" in data and "category" not in data:
            data["category"] = data["evidence_type"]
        super().__init__(**data)


class TokenMetricsResponse(BaseModel):
    assessment_id: str
    raw_tokens: int
    retained_tokens: int
    reduction_pct: float
    budget: int
    budget_allocated: Optional[int] = None
    budget_exceeded: bool
    protected_chunks: int

    def __init__(self, **data: Any):
        if "budget" in data and "budget_allocated" not in data:
            data["budget_allocated"] = data["budget"]
        super().__init__(**data)


class JuryOpinionResponse(BaseModel):
    id: int
    assessment_id: str
    role: str
    verdict_signal: str
    confidence: float
    reasoning_summary: str
    claims: List[Any] = Field(default_factory=list)
    evidence_refs: List[str] = Field(default_factory=list)


class VerdictResponse(BaseModel):
    assessment_id: str
    verdict: str  # "ACCEPT", "REJECT", "ABSTAIN"
    confidence: float
    p_correct: float
    explanation: str
    structural_triggers_fired: bool = False
    opinions: List[JuryOpinionResponse]
    token_metrics: Optional[TokenMetricsResponse]
    duration_ms: float
    patch_hash: str


# -----------------------------------------------------------------------------
# Evaluation Lab & Monitoring Models
# -----------------------------------------------------------------------------
class BenchmarkCohortItem(BaseModel):
    instance_id: str
    defect_cluster_id: str
    dataset_source: str
    dataset: Optional[str] = None
    bug_report_ref: str
    language: str
    patch_token_count_cl100k: int
    canonical_test_commands: List[str]


class BenchmarkCohortResponse(BaseModel):
    manifest_id: str
    total_instances: int
    instances: List[BenchmarkCohortItem]


class EvaluationRunRequest(BaseModel):
    config_name: str = "C_semantic_knapsack_lossless"
    token_budget: int = 2000
    instance_ids: Optional[List[str]] = None


class EvaluationResultResponse(BaseModel):
    total_instances: int
    completed: int
    failed: int
    accept_count: int
    reject_count: int
    abstain_count: int
    decided_accuracy: Optional[float] = None
    selective_risk: Optional[float] = None
    avg_tokens_used: float
    avg_latency_ms: float
    runs: List[Dict[str, Any]]


class SystemHealthResponse(BaseModel):
    status: str
    backend_version: str
    database: str
    model_provider: str
    active_executions: int
    total_assessments: int
    storage_size_bytes: int


class DashboardSummary(BaseModel):
    total_assessments: int
    accept_count: int
    reject_count: int
    abstain_count: int
    project_count: int
    repository_count: int
    avg_confidence: float
    avg_duration_ms: float
    avg_tokens: float
    recent_assessments: List[Dict[str, Any]] = Field(default_factory=list)


class SystemHealth(BaseModel):
    status: str
    version: str
    release_identity: Dict[str, Any] = Field(default_factory=dict)
    python_version: str
    platform: str
    database: Dict[str, Any]
    llm_providers: Dict[str, bool]
    uptime_seconds: int
    system_resources: Dict[str, Any]
    execution_counts: Dict[str, int]


class SettingsModel(BaseModel):
    default_token_budget: int = 2000
    default_optimizer_config: str = "config_c"
    decision_threshold_accept: float = 0.75
    decision_threshold_reject: float = 0.60
    active_model_provider: str = "deterministic_engine"
    auto_run_adversarial_tests: bool = True
    theme: str = "dark"
    max_evidence_items: int = 25


class SettingUpdate(BaseModel):
    default_token_budget: Optional[int] = None
    default_optimizer_config: Optional[str] = None
    decision_threshold_accept: Optional[float] = None
    decision_threshold_reject: Optional[float] = None
    active_model_provider: Optional[str] = None
    auto_run_adversarial_tests: Optional[bool] = None
    theme: Optional[str] = None
    max_evidence_items: Optional[int] = None

