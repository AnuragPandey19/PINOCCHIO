"""Data models and schemas for Token Optimizer Testing Interface."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DoctorComponentStatus(BaseModel):
    name: str
    status: str
    details: str
    is_ok: bool


class SystemDiagnosticResponse(BaseModel):
    package_name: str
    package_version: str
    python_version: str
    operating_system: str
    machine: str
    components: List[DoctorComponentStatus]
    is_healthy: bool
    last_test_run: Optional[Dict[str, Any]] = None
    recent_experiments_count: int = 0
    recent_benchmarks_count: int = 0


class ParseCodeRequest(BaseModel):
    content: str
    filename: str = "snippet.py"
    language: Optional[str] = None


class ParseCodeResponse(BaseModel):
    filename: str
    detected_language: str
    tokens: int
    functions: List[str]
    classes: List[str]
    imports: List[str]
    status: str
    error: Optional[str] = None


class OptimizeRequest(BaseModel):
    code: Optional[str] = None
    filename: str = "main.py"
    language: Optional[str] = None
    repo_files: Optional[Dict[str, str]] = None
    patch_diff: str = ""
    token_budget: int = 1000
    config: str = "CONFIG_C"
    use_compression: bool = False
    custom_chunks: Optional[List[Dict[str, Any]]] = None


class ChunkMetadata(BaseModel):
    chunk_id: str
    file_path: str
    symbol_name: str
    tokens: int
    category: str
    is_protected: bool
    score: float
    content: str
    provenance: Dict[str, Any] = Field(default_factory=dict)
    compression_info: Optional[Dict[str, Any]] = None


class OptimizeResponse(BaseModel):
    experiment_id: str
    timestamp: str
    package_version: str
    status: str
    is_compliant: bool
    requested_budget: int
    effective_budget: int
    original_tokens: int
    retained_tokens: int
    token_savings: int
    compression_pct: float
    overflow_tokens: int
    runtime_ms: float
    selected_chunks: List[ChunkMetadata]
    excluded_chunks: List[ChunkMetadata]
    serialized_markdown: str
    recovery_action: Optional[str] = None
    message: str = ""


class RunTestsRequest(BaseModel):
    suite: str = "all"  # all, unit, integration, budget, compression, parsers, cli
    verbose: bool = True


class TestResultItem(BaseModel):
    test_id: str
    name: str
    suite: str
    status: str  # PASSED, FAILED, SKIPPED, ERROR
    duration_s: float
    message: Optional[str] = None


class RunTestsResponse(BaseModel):
    timestamp: str
    total_collected: int
    passed: int
    failed: int
    skipped: int
    deselected: int
    duration_seconds: float
    tests: List[TestResultItem]
    stdout: str
    stderr: str
    command: str
    all_passed: bool


class BenchmarkRunRequest(BaseModel):
    budgets: List[int] = Field(default_factory=lambda: [500, 1000, 1500, 2000])
    item_count: int = 100
    benchmark_type: str = "synthetic"  # synthetic, real_repo


class BenchmarkComparisonItem(BaseModel):
    budget: int
    dp_items: int
    dp_tokens: int
    dp_score: float
    dp_dropped_items: int = 0
    dp_dropped_tokens: int = 0
    dp_runtime_ms: float
    greedy_items: int
    greedy_tokens: int
    greedy_score: float
    greedy_dropped_items: int = 0
    greedy_dropped_tokens: int = 0
    greedy_runtime_ms: float
    optimality_ratio: float


class BenchmarkRunResponse(BaseModel):
    timestamp: str
    benchmark_type: str
    dataset_name: str
    item_count: int
    comparisons: List[BenchmarkComparisonItem]
    average_optimality_ratio: float
    average_speedup: float


class CustomTestCase(BaseModel):
    case_id: str
    title: str
    description: str
    language: str
    source_code: str
    patch_diff: str = ""
    token_budget: int = 1000
    config: str = "CONFIG_C"
    expected_status: str = "SUCCESS_WITHIN_BUDGET"
    expected_max_tokens: Optional[int] = None
    created_at: str
    last_run_result: Optional[Dict[str, Any]] = None


class ExportReportRequest(BaseModel):
    experiment_id: Optional[str] = None
    format: str = "markdown"  # markdown, json, html, csv
    experiment_data: Optional[Dict[str, Any]] = None
