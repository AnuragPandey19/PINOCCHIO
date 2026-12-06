"""TokenOptimizer: High-Level Clean Public API for Standalone Use.

Provides a unified, ergonomic developer entrypoint for AST-based code segmenting,
dual-dimension relevance scoring, 0-1 knapsack budget optimization, and syntax-aware compression.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from token_optimizer.adapters.base_ast_adapter import GrammarUnavailableError, ParsedASTResult
from token_optimizer.adapters.parser_registry import get_global_registry
from token_optimizer.algorithms.scoring_and_knapsack import (
    BudgetConflictException,
    OptimizationStatus,
    RecoveryAction,
    RecoveryResult,
    ScoredChunk,
    TokenScoringEngine,
    execute_protected_recovery_sequence,
    solve_exact_01_knapsack,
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
    syntax_aware_compress,
    syntax_aware_compress_evaluated,
)
from token_optimizer.core.contracts import EvidenceCategory, TaskType
from token_optimizer.integration.pipeline_connector import (
    EvidenceItem,
    OptimizerConfiguration,
    PipelineIngestionData,
    PipelineOptimizationResult,
    TokenOptimizerPipelineConnector,
    estimate_tokens,
)


@dataclass
class OptimizationOutcome:
    """Structured result returned by token optimizer with explicit status and overflow tracking."""
    status: OptimizationStatus
    selected_chunks: List[ScoredChunk]
    total_retained_tokens: int
    total_score: float
    budget: int
    effective_budget: int = 0
    overflow_tokens: int = 0
    recovery_action: Optional[str] = None
    bundles: List[List[ScoredChunk]] = field(default_factory=list)
    message: str = ""
    compression_details: Dict[str, Any] = field(default_factory=dict)

    # Backwards compatibility: allow unpacking as (selected_chunks, total_tokens, total_score)
    def __iter__(self):
        yield self.selected_chunks
        yield self.total_retained_tokens
        yield self.total_score

    def __getitem__(self, index):
        return (self.selected_chunks, self.total_retained_tokens, self.total_score)[index]

    @property
    def is_compliant(self) -> bool:
        """Returns True if the optimization outcome strictly fits within the budget."""
        return self.overflow_tokens == 0 and self.status in (
            OptimizationStatus.SUCCESS_WITHIN_BUDGET,
            OptimizationStatus.RECOVERY_SUCCEEDED,
        )


class TokenOptimizer:
    """High-level standalone Token Optimizer facade.

    Features:
    - Multi-language AST extraction (Python native, Java, JS, TS, C, C++ via Tree-Sitter).
    - Dual-dimension evidence priority scoring (relevance + marginal diversity).
    - Exact 0-1 Knapsack DP solver with Greedy Density fallback.
    - 4-step protected evidence recovery ladder (prevents silent drops).
    - Syntax-aware lossy and lossless AST code compression.
    - Strict token-budget compliance and provenance retention.
    """

    def __init__(
        self,
        default_budget: int = 2000,
        default_config: OptimizerConfiguration = OptimizerConfiguration.CONFIG_C,
    ) -> None:
        self.default_budget = default_budget
        self.default_config = default_config
        self.registry = get_global_registry()
        self.scoring_engine = TokenScoringEngine()
        self.symbol_resolver = SemanticSymbolResolver()
        self._connector: Optional[TokenOptimizerPipelineConnector] = None

    @property
    def connector(self) -> TokenOptimizerPipelineConnector:
        """Lazily loaded pipeline connector for downstream integrations."""
        if self._connector is None:
            self._connector = TokenOptimizerPipelineConnector()
        return self._connector

    def optimize_files(
        self,
        repo_files: Dict[str, str],
        patch_diff: str = "",
        token_budget: Optional[int] = None,
        config: Optional[OptimizerConfiguration] = None,
        language: Optional[str] = None,
        issue_text: str = "",
        instance_id: str = "standalone_instance",
    ) -> PipelineOptimizationResult:
        """Optimizes a repository file dictionary within the specified token budget.

        Args:
            repo_files: Dict mapping relative file paths to file contents.
            patch_diff: Unified diff representing modified code (used to anchor protected symbols).
            token_budget: Maximum allowed token budget for retained context.
            config: Optimization configuration profile (CONFIG_A, B, C, D, or E).
            language: Optional explicit language override.
            issue_text: Optional issue description text.
            instance_id: Opaque tracking identifier.

        Returns:
            PipelineOptimizationResult containing retained chunks, serialized Markdown,
            token metrics, and provenance metadata.
        """
        budget = token_budget if token_budget is not None else self.default_budget
        cfg = config if config is not None else self.default_config

        ingestion = PipelineIngestionData(
            instance_id=instance_id,
            patch_diff=patch_diff,
            repo_files=repo_files,
            issue_text=issue_text,
            language=language,
            token_budget=budget,
        )

        return self.connector.optimize_evidence_bundle(ingestion, cfg)

    def optimize_chunks(
        self,
        chunks: List[ScoredChunk],
        token_budget: int,
        use_compression: bool = False,
        language: Optional[str] = None,
    ) -> OptimizationOutcome:
        """Mathematical knapsack selection over pre-scored chunks with explicit budget tracking.

        Args:
            chunks: List of ScoredChunk objects with token costs, scores, and protected flags.
            token_budget: Token capacity ceiling.
            use_compression: Whether to apply syntax-aware compression to non-protected chunks.
            language: Programming language for compression syntax parsing.

        Returns:
            OptimizationOutcome containing status, retained chunks, tokens, score, and overflow.
            Can also be unpacked as (selected_chunks, total_tokens, total_score) for backwards compatibility.
        """
        prot_chunks = [c for c in chunks if c.is_protected]
        aux_chunks = [c for c in chunks if not c.is_protected]
        prot_tokens = sum(c.tokens for c in prot_chunks)

        if token_budget <= 0:
            if prot_chunks:
                return OptimizationOutcome(
                    status=OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW,
                    selected_chunks=prot_chunks,
                    total_retained_tokens=prot_tokens,
                    total_score=sum(c.score for c in prot_chunks),
                    budget=token_budget,
                    effective_budget=0,
                    overflow_tokens=prot_tokens,
                    bundles=[prot_chunks],
                    message=f"Zero token budget cannot accommodate {len(prot_chunks)} protected chunks ({prot_tokens} tokens).",
                )
            return OptimizationOutcome(
                status=OptimizationStatus.SUCCESS_WITHIN_BUDGET,
                selected_chunks=[],
                total_retained_tokens=0,
                total_score=0.0,
                budget=token_budget,
                effective_budget=0,
                overflow_tokens=0,
                bundles=[[]],
                message="Zero budget with zero protected chunks.",
            )

        # Prepare auxiliary chunks (with optional compression)
        compression_details: Dict[str, Any] = {}
        if use_compression:
            compressed_aux: List[ScoredChunk] = []
            for c in aux_chunks:
                eval_res = syntax_aware_compress_evaluated(c.content, language=language)
                compression_details[c.chunk_id] = {
                    "original_tokens": eval_res.original_tokens,
                    "compressed_tokens": eval_res.compressed_tokens,
                    "chosen_representation": eval_res.chosen_representation,
                    "compression_savings": eval_res.compression_savings,
                    "accepted": eval_res.accepted,
                    "reason": eval_res.reason,
                }
                if eval_res.accepted:
                    compressed_aux.append(
                        ScoredChunk(
                            chunk_id=c.chunk_id,
                            content=eval_res.final_code,
                            tokens=eval_res.final_tokens,
                            category=c.category,
                            is_protected=False,
                            score=c.score,
                        )
                    )
                else:
                    compressed_aux.append(c)
            aux_to_solve = compressed_aux
        else:
            aux_to_solve = aux_chunks

        # Case 1: Protected evidence fits within requested budget
        if prot_tokens <= token_budget:
            rem_budget = token_budget - prot_tokens
            selected_aux, _, _ = solve_exact_01_knapsack(aux_to_solve, rem_budget)
            retained = list(prot_chunks) + selected_aux
            total_tokens = sum(c.tokens for c in retained)
            total_score = sum(c.score for c in retained)

            return OptimizationOutcome(
                status=OptimizationStatus.SUCCESS_WITHIN_BUDGET,
                selected_chunks=retained,
                total_retained_tokens=total_tokens,
                total_score=total_score,
                budget=token_budget,
                effective_budget=token_budget,
                overflow_tokens=0,
                bundles=[retained],
                message="Optimization succeeded within requested token budget.",
                compression_details=compression_details,
            )

        # Case 2: Protected evidence exceeds budget -> Execute recovery sequence
        recovery_attempted: Optional[str] = None
        try:
            rec = execute_protected_recovery_sequence(
                prot_chunks, aux_to_solve, token_budget, allow_dynamic_escalation=True
            )
            recovery_attempted = str(rec.recovery_action) if rec.recovery_action else "DYNAMIC_RECOVERY"

            if rec.status == OptimizationStatus.BUNDLE_SPLIT_REQUIRED or rec.status == "recovery_split_into_multiple_bundles":
                b0 = rec.bundles[0] if rec.bundles else prot_chunks
                tokens_b0 = sum(c.tokens for c in b0)
                score_b0 = sum(c.score for c in b0)
                return OptimizationOutcome(
                    status=OptimizationStatus.BUNDLE_SPLIT_REQUIRED,
                    selected_chunks=b0,
                    total_retained_tokens=tokens_b0,
                    total_score=score_b0,
                    budget=token_budget,
                    effective_budget=rec.effective_budget,
                    overflow_tokens=max(0, tokens_b0 - token_budget),
                    recovery_action=recovery_attempted,
                    bundles=rec.bundles,
                    message=f"Evidence split into {len(rec.bundles)} targeted sub-bundles respecting budget.",
                    compression_details=compression_details,
                )

            if rec.bundles and len(rec.bundles) > 0 and len(rec.bundles[0]) > 0:
                selected_bundle = rec.bundles[0]
                bundle_tokens = sum(c.tokens for c in selected_bundle)
                bundle_score = sum(c.score for c in selected_bundle)

                if bundle_tokens <= token_budget:
                    return OptimizationOutcome(
                        status=OptimizationStatus.RECOVERY_SUCCEEDED,
                        selected_chunks=selected_bundle,
                        total_retained_tokens=bundle_tokens,
                        total_score=bundle_score,
                        budget=token_budget,
                        effective_budget=rec.effective_budget,
                        overflow_tokens=0,
                        recovery_action=recovery_attempted,
                        bundles=rec.bundles,
                        message="Recovery succeeded in reducing evidence within requested budget.",
                        compression_details=compression_details,
                    )
                else:
                    # Escalated budget or oversized protected bundle
                    overflow = bundle_tokens - token_budget
                    return OptimizationOutcome(
                        status=OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW,
                        selected_chunks=selected_bundle,
                        total_retained_tokens=bundle_tokens,
                        total_score=bundle_score,
                        budget=token_budget,
                        effective_budget=rec.effective_budget,
                        overflow_tokens=overflow,
                        recovery_action=recovery_attempted,
                        bundles=rec.bundles,
                        message=(
                            f"Protected evidence overflow: {bundle_tokens} tokens retained vs {token_budget} budget "
                            f"(overflow: +{overflow} tokens). Dynamic escalation to {rec.effective_budget} required."
                        ),
                        compression_details=compression_details,
                    )

        except BudgetConflictException as bce:
            recovery_attempted = f"BUDGET_CONFLICT: {bce}"
        except Exception as ex:
            recovery_attempted = f"ERROR: {ex}"

        # Fallback when recovery cannot satisfy or returns no bundles:
        # INVARIANT: Never silently drop protected chunks!
        overflow = prot_tokens - token_budget
        return OptimizationOutcome(
            status=OptimizationStatus.RECOVERY_FAILED,
            selected_chunks=prot_chunks,
            total_retained_tokens=prot_tokens,
            total_score=sum(c.score for c in prot_chunks),
            budget=token_budget,
            effective_budget=token_budget,
            overflow_tokens=overflow,
            recovery_action=recovery_attempted or "RECOVERY_FAILED_FALLBACK_RETAIN_PROTECTED",
            bundles=[prot_chunks],
            message=(
                f"Recovery sequence failed to fit budget. Protected evidence ({prot_tokens} tokens) "
                f"exceeds budget ({token_budget} tokens) by {overflow} tokens. "
                f"All protected evidence retained without silent truncation."
            ),
            compression_details=compression_details,
        )

    def compress_code(self, code: str, language: Optional[str] = "python", retain_if_larger: bool = True) -> str:
        """Applies syntax-aware compression to remove unreferenced bodies and redundant comments.
        
        Args:
            code: Source code text.
            language: Language name (python, java, javascript, typescript, cpp).
            retain_if_larger: When True, retains original code if compression increases tokens.
        """
        if retain_if_larger:
            return syntax_aware_compress_evaluated(code, language=language).final_code
        return syntax_aware_compress(code, language=language)

    def compress_code_detailed(self, code: str, language: Optional[str] = "python") -> CompressionEvaluation:
        """Returns comprehensive evaluation with original vs compressed tokens, savings, and reason."""
        return syntax_aware_compress_evaluated(code, language=language)

    def parse_file(self, content: str, filename: str, language: Optional[str] = None) -> ParsedASTResult:
        """Parses a source file into structural AST symbols, classes, functions, and imports.
        
        Raises:
            GrammarUnavailableError: When Tree-Sitter grammar for the target language is missing.
        """
        lang = language or self.registry.detect_language(content, filename)
        return self.registry.parse(content, filename, lang)

    def estimate_tokens(self, text: str) -> int:
        """Returns canonical BPE token estimate for text."""
        return estimate_tokens(text)
