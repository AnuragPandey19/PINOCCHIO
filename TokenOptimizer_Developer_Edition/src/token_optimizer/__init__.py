"""Token Optimizer package root."""

from token_optimizer.core.contracts import (
    EvidenceCategory,
    EvidenceChunkRecord,
    HolisticTokenAccounting,
    TaskType,
)
from token_optimizer.algorithms.scoring_and_knapsack import (
    BudgetConflictException,
    OptimizationStatus,
    RecoveryAction,
    RecoveryResult,
    ScoredChunk,
    TaskBudgetEngine,
    TokenScoringEngine,
    TwoStageDeduplicator,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
)
from token_optimizer.algorithms.semantic_dependency_engine import (
    DependencyTier,
    EvidencePurityCalculator,
    MultiHopDependencyGraph,
    SemanticDependencyEdge,
    SemanticSymbolResolver,
)
from token_optimizer.algorithms.syntax_aware_compressor import (
    CompressionEvaluation,
    SyntaxAwareCompressor,
    syntax_aware_compress,
    syntax_aware_compress_evaluated,
)
from token_optimizer.adapters.base_ast_adapter import GrammarUnavailableError
from token_optimizer.adapters.parser_registry import (
    ParserRegistry,
    get_global_registry,
)
from token_optimizer.integration.pipeline_connector import (
    CIEvidenceStatus,
    EvidenceItem,
    OptimizerConfiguration,
    PipelineIngestionData,
    PipelineOptimizationResult,
    TokenOptimizerPipelineConnector,
    estimate_tokens,
)
from token_optimizer.optimizer import OptimizationOutcome, TokenOptimizer

__version__ = "1.1.0"

__all__ = [
    "__version__",
    "TokenOptimizer",
    "OptimizationOutcome",
    "CompressionEvaluation",
    "syntax_aware_compress_evaluated",
    "GrammarUnavailableError",
    "OptimizerConfiguration",
    "PipelineOptimizationResult",
    "PipelineIngestionData",
    "EvidenceItem",
    "ScoredChunk",
    "EvidenceChunkRecord",
    "EvidenceCategory",
    "TaskType",
    "RecoveryAction",
    "RecoveryResult",
    "BudgetConflictException",
    "OptimizationStatus",
    "TaskBudgetEngine",
    "TokenScoringEngine",
    "TwoStageDeduplicator",
    "solve_exact_01_knapsack",
    "solve_greedy_density_knapsack",
    "DependencyTier",
    "EvidencePurityCalculator",
    "MultiHopDependencyGraph",
    "SemanticDependencyEdge",
    "SemanticSymbolResolver",
    "SyntaxAwareCompressor",
    "syntax_aware_compress",
    "ParserRegistry",
    "get_global_registry",
    "TokenOptimizerPipelineConnector",
    "CIEvidenceStatus",
    "estimate_tokens",
    "HolisticTokenAccounting",
]
