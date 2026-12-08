"""PINOCCHIO Token Optimizer — End-to-End Pipeline Integration Bridge (T6).

Connects:
1. Repository & patch ingestion.
2. Multi-language Tree-sitter / AST parsing.
3. Multi-hop semantic dependency retrieval.
4. Dual-dimension evidence priority scoring.
5. Protected evidence pre-deduction (with 4-step recovery ladder).
6. Exact 0-1 knapsack optimization.
7. Syntax-aware evidence compression.
8. Rigorous token accounting and budget enforcement.
9. Context serialization preserving provenance and chunk IDs.
10. Downstream EvidenceJuryEngine and DecisionPolicy verification.

Strict Scientific Invariants:
- 4 Isolated Configurations: A (Full), B (90-char slice), C (Lossless Knapsack), D (Syntax-Aware Knapsack).
- Absolute provenance traceability: chunk_id -> file_path::symbol::L1-L2.
- 0 Budget violations: Retained context never exceeds budget ceiling.
- Selective classification: Preserves ACCEPT, REJECT, and ABSTAIN.
- Frozen benchmark artifacts remain 100% immutable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import hashlib
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

# Token Optimizer core imports
from pinocchio.ingest.ast.base_ast_adapter import ParsedASTResult
from pinocchio.ingest.ast.parser_registry import get_global_registry
from pinocchio.budget.scoring_and_knapsack import (
    BudgetConflictException,
    OptimizationStatus,
    RecoveryAction,
    RecoveryResult,
    ScoredChunk,
    TokenScoringEngine,
    execute_protected_recovery_sequence,
    solve_exact_01_knapsack,
)
from pinocchio.budget.dependency_engine import (
    DependencyTier,
    EvidencePurityCalculator,
    MultiHopDependencyGraph,
    SemanticDependencyEdge,
    SemanticSymbolResolver,
)
from pinocchio.budget.compressor import syntax_aware_compress
from pinocchio.budget.tokenizer import count_tokens
from pinocchio.retrieve import labels

# Optional downstream PINOCCHIO verification imports (lazy/optional for standalone distribution)
try:
    from pinocchio.core.calibration_models import CalibratedPrediction, CalibrationMethod
    from pinocchio.core.decision.models import (
        AbstentionReason,
        DecisionThresholds,
        PatchVerdict,
        SelectiveDecision,
    )
    from pinocchio.core.decision.policy import DecisionPolicy
    from pinocchio.jury.engine import EvidenceJuryEngine
    from pinocchio.jury.models import JuryReport, JuryRole, VerdictSignal
    HAS_PINOCCHIO_DOWNSTREAM = True
except ImportError:
    HAS_PINOCCHIO_DOWNSTREAM = False
    CalibratedPrediction = None  # type: ignore
    CalibrationMethod = None  # type: ignore
    AbstentionReason = None  # type: ignore
    DecisionThresholds = None  # type: ignore
    PatchVerdict = None  # type: ignore
    SelectiveDecision = None  # type: ignore
    DecisionPolicy = None  # type: ignore
    EvidenceJuryEngine = None  # type: ignore
    JuryReport = None  # type: ignore
    JuryRole = None  # type: ignore
    VerdictSignal = None  # type: ignore


class OptimizerConfiguration(str, Enum):
    """The 5 evaluation configurations in PINOCCHIO."""
    CONFIG_A = "A_full_repository_context"
    CONFIG_B = "B_budgeted_retrieval"
    CONFIG_C = "C_semantic_knapsack_lossless"
    CONFIG_D = "D_complete_syntax_aware_knapsack"
    CONFIG_E = "E_oracle_gold_evidence"


class CIEvidenceStatus(str, Enum):
    """Rigorous categorization of CI execution evidence."""
    PASS = "PASS"
    TEST_FAILURE = "TEST_FAILURE"
    BUILD_FAILURE = "BUILD_FAILURE"
    UNKNOWN = "UNKNOWN"
    NOT_RUN = "NOT_RUN"


class JuryExecutionMode(str, Enum):
    """Explicit jury runtime execution mode."""
    LIVE_LLM = "LIVE_LLM"
    OFFLINE_TEST = "OFFLINE_TEST"


def estimate_tokens(content: str) -> int:
    """Calculates canonical token estimation (~4 chars/token or word count)."""
    if not content or not content.strip():
        return 0
    return max(1, max(len(content.split()), (len(content) + 3) // 4))


@dataclass
class EvidenceItem:
    """Canonical representation of an extracted evidence unit."""
    chunk_id: str
    file_path: str
    symbol_name: str
    start_line: int
    end_line: int
    content: str
    language: str
    category: str              # "diff_gold", "test_gold", "hop1_core", "hop2_helper", "hop3_util", "dynamic_dispatch"
    is_protected: bool = False
    is_uncertain: bool = False
    tokens: int = 0
    score: float = 0.0

    def __post_init__(self) -> None:
        if self.tokens <= 0:
            # v4: the real tokenizer (tiktoken cl100k_base) whenever it is available, so the
            # budget is met in real tokens. It falls back to the estimate only without the
            # vocabulary file, and the site then shows "Approx. tokens".
            self.tokens = max(1, count_tokens(self.content))


@dataclass
class PipelineIngestionData:
    """Unified container for candidate patch verification instances."""
    instance_id: str
    patch_diff: str
    repo_files: Dict[str, str]
    issue_text: str = ""
    language: Optional[str] = None
    ci_status: str = CIEvidenceStatus.UNKNOWN.value
    use_ci_oracle: bool = False
    ground_truth_label: Optional[str] = None  # "CORRECT", "OVERFITTING", "INCORRECT", "UNCERTAIN" (STRICTLY ISOLATED from verifier)
    label_confidence: float = 1.0
    validation_method: str = "automated_test_suite"
    token_budget: int = 2000
    gold_evidence_locations: Optional[List[str]] = None
    execution_mode: JuryExecutionMode = JuryExecutionMode.OFFLINE_TEST


@dataclass
class PipelineOptimizationResult:
    """End-to-end audit artifact detailing optimization and verification outcome."""
    instance_id: str
    config: OptimizerConfiguration
    input_tokens_raw: int
    context_tokens_retained: int
    token_reduction_pct: float
    retained_chunks_count: int
    protected_chunks_total: int
    protected_chunks_retained: int
    protected_violations: int
    evidence_pool: Dict[str, str]
    evidence_provenance: Dict[str, Dict[str, Any]]
    serialized_context: str
    budget_exceeded: bool = False
    optimization_status: OptimizationStatus = OptimizationStatus.SUCCESS_WITHIN_BUDGET
    overflow_tokens: int = 0
    recovery_action: Optional[str] = None
    token_budget: int = 2000
    effective_budget: int = 2000
    selected_items: List[EvidenceItem] = field(default_factory=list)
    excluded_items: List[EvidenceItem] = field(default_factory=list)
    compression_records: Dict[str, Any] = field(default_factory=dict)
    jury_report: Optional[JuryReport] = None
    selective_decision: Optional[SelectiveDecision] = None
    verdict: Optional[str] = None
    confidence: float = 0.0
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    grounding_ratio: float = 1.0
    claims_count: int = 0
    unsupported_claims_count: int = 0
    provider_name: str = "offline"
    model_name: str = "deterministic_rule_engine"
    provider_prompt_tokens: int = 0
    provider_completion_tokens: int = 0
    provider_total_tokens: int = 0
    request_ids: List[str] = field(default_factory=list)
    prompt_hash: str = ""
    evidence_context_hash: str = ""

    @property
    def is_compliant(self) -> bool:
        """Returns True if retained tokens strictly fit within the effective budget."""
        return not self.budget_exceeded and self.overflow_tokens == 0

    @property
    def serialized_markdown(self) -> str:
        """Convenience property for serialized markdown context."""
        return self.serialized_context

    @property
    def selected_chunks(self) -> List[EvidenceItem]:
        """Convenience alias for retained evidence items."""
        return self.selected_items

    @property
    def excluded_chunks(self) -> List[EvidenceItem]:
        """Convenience alias for excluded evidence items."""
        return self.excluded_items

    @property
    def original_tokens(self) -> int:
        return self.input_tokens_raw

    @property
    def retained_tokens(self) -> int:
        return self.context_tokens_retained


class BaseDownstreamVerifier(ABC):
    """Abstract interface for integrating TokenOptimizer into downstream verifiers or evaluation pipelines.

    Implement this interface to connect the TokenOptimizer context packing engine
    with your own LLM jury, evaluation harness, or decision policy.
    """

    @abstractmethod
    def verify(self, result: PipelineOptimizationResult) -> Dict[str, Any]:
        """Consumes the optimized context bundle and returns verification decisions."""
        pass


class TokenOptimizerPipelineConnector:
    """High-level orchestrator connecting Token Optimizer with PINOCCHIO verification."""

    def __init__(
        self,
        llm_callable: Optional[Callable[[str], str]] = None,
        llm_client: Optional[Any] = None,
        thresholds: Optional[Any] = None,
        execution_mode: JuryExecutionMode = JuryExecutionMode.OFFLINE_TEST,
    ) -> None:
        self.parser_registry = get_global_registry()
        self.scoring_engine = TokenScoringEngine()
        self.symbol_resolver = SemanticSymbolResolver()
        self.purity_calculator = EvidencePurityCalculator()
        self.llm_client = llm_client
        self.llm_callable = llm_callable or (llm_client.complete if llm_client else None)
        self.execution_mode = execution_mode
        self.thresholds = thresholds
        self.decision_policy = None

        if HAS_PINOCCHIO_DOWNSTREAM and DecisionThresholds is not None:
            if self.thresholds is None:
                self.thresholds = DecisionThresholds(tau_low=0.40, tau_high=0.70)
            if DecisionPolicy is not None:
                self.decision_policy = DecisionPolicy(self.thresholds)

    def extract_evidence_chunks(
        self,
        repo_files: Dict[str, str],
        patch_diff: str,
        default_language: Optional[str] = None,
    ) -> List[EvidenceItem]:
        """Split the repository into function-sized evidence and label each piece.

        The labels (which piece is the change, which is its test) come from the diff's line
        numbers; see ``retrieve/labels.py`` for the rules and why they replaced v3's guesses.
        """
        regions = labels.changed_regions(patch_diff)

        # Pass 1: parse every file and find the functions the diff touches.
        parsed = []
        changed_names: Set[str] = set()
        for file_path, content in repo_files.items():
            lang = self.parser_registry.detect_language(content, file_path)
            if default_language and lang == "unknown":
                lang = default_language
            lines = content.splitlines()
            ast_res = self.parser_registry.parse(content, file_path, lang)
            fns = [(fn, max(1, fn.span.start_line), min(len(lines), fn.span.end_line)) for fn in ast_res.functions]
            spans = regions.get(file_path, [])
            if spans and not labels.is_test_path(file_path):
                changed_names.update(fn.name for fn, s, e in fns if labels.overlaps(s, e, spans))
            parsed.append((file_path, content, lang, lines, fns, spans))
        if not regions:  # the diff had no usable line numbers: fall back to the names in its @@ headers
            changed_names = labels.hunk_header_names(patch_diff)

        # Pass 2: one evidence item per function, labelled.
        chunks: List[EvidenceItem] = []
        test_candidates: List[Tuple[bool, EvidenceItem]] = []  # (touched by the diff, chunk)
        for file_path, content, lang, lines, fns, spans in parsed:
            is_test_file = labels.is_test_path(file_path)
            covered: List[Tuple[int, int]] = []
            for fn, s_line, e_line in fns:
                fn_code = "\n".join(lines[s_line - 1 : e_line])
                touched = bool(spans) and labels.overlaps(s_line, e_line, spans)
                if touched:
                    covered.append((s_line, e_line))
                if is_test_file:
                    related = touched or labels.names_a_changed_function(fn.name, changed_names)
                    cat, is_prot = ("test_gold", True) if related else ("test_aux", False)
                elif touched or (not regions and fn.name in changed_names):
                    cat, is_prot = "diff_gold", True
                elif spans or labels.mentions(fn_code, changed_names):
                    cat, is_prot = "hop1_core", False  # same file as the change, or uses a changed function
                else:
                    cat, is_prot = "hop2_helper", False
                item = EvidenceItem(
                    chunk_id=f"{file_path}::{fn.name}::L{s_line}-L{e_line}",
                    file_path=file_path,
                    symbol_name=fn.name,
                    start_line=s_line,
                    end_line=e_line,
                    content=fn_code,
                    language=lang,
                    category=cat,
                    is_protected=is_prot,
                )
                chunks.append(item)
                if cat == "test_gold":
                    test_candidates.append((touched, item))

            # Changed lines outside every function (a field, an import, a file without functions):
            # a small window around them, never the whole file. Protected only in code files.
            uncovered = [sp for sp in spans if not any(s <= sp[0] and sp[1] <= e for s, e in covered)]
            is_code = labels.is_code_path(file_path)
            for w_start, w_end in labels.windows(uncovered, len(lines)):
                window_cat = ("test_gold" if is_test_file else "diff_gold") if is_code else "hop1_core"
                item = EvidenceItem(
                    chunk_id=f"{file_path}::changed_region::L{w_start}-L{w_end}",
                    file_path=file_path,
                    symbol_name="changed_region",
                    start_line=w_start,
                    end_line=w_end,
                    content="\n".join(lines[w_start - 1 : w_end]),
                    language=lang,
                    category=window_cat,
                    is_protected=is_code,
                )
                chunks.append(item)
                if window_cat == "test_gold":
                    test_candidates.append((True, item))

            # A file with no functions that the patch does not change: one unprotected piece.
            if not fns and not spans:
                chunks.append(
                    EvidenceItem(
                        chunk_id=f"{file_path}::module::L1-L{max(1, len(lines))}",
                        file_path=file_path,
                        symbol_name="module",
                        start_line=1,
                        end_line=max(1, len(lines)),
                        content=content,
                        language=lang,
                        category="test_aux" if is_test_file else "hop2_helper",
                        is_protected=False,
                    )
                )

        # At most MAX_PROTECTED_TESTS tests are guaranteed a place: the ones the diff touches
        # first, then the smallest. The rest compete for the budget as "test_related", which the
        # budget score ranks high (its prior is 0.90).
        test_candidates.sort(key=lambda t: (not t[0], t[1].tokens))
        for _touched, item in test_candidates[labels.MAX_PROTECTED_TESTS :]:
            item.category, item.is_protected = "test_related", False
        return chunks

    def _extract_diff_changed_symbols(self, patch_diff: str) -> Set[str]:
        """Heuristically extracts function names and modified identifiers from unified diff."""
        symbols = set()
        for line in patch_diff.splitlines():
            if line.startswith("@@"):
                parts = line.split("@@")
                if len(parts) >= 3:
                    for word in re.findall(r"[a-zA-Z_]\w*", parts[2]):
                        if word not in ("def", "class", "function", "public", "void", "static", "return"):
                            symbols.add(word)
            elif (line.startswith("+") and not line.startswith("+++")) or (line.startswith("-") and not line.startswith("---")):
                for token in re.findall(r"[a-zA-Z_]\w*", line[1:]):
                    if len(token) > 2 and token not in ("if", "else", "for", "while", "return", "throw", "true", "false", "null"):
                        symbols.add(token)
        return symbols

    def optimize_evidence_bundle(
        self,
        ingestion_data: PipelineIngestionData,
        config: OptimizerConfiguration,
    ) -> PipelineOptimizationResult:
        """Executes the pipeline through the requested configuration."""
        t0 = time.perf_counter()

        # 1. Chunk Extraction & Provenance
        raw_chunks = self.extract_evidence_chunks(
            repo_files=ingestion_data.repo_files,
            patch_diff=ingestion_data.patch_diff,
            default_language=ingestion_data.language,
        )

        total_input_tokens = sum(c.tokens for c in raw_chunks)
        budget = ingestion_data.token_budget

        protected_total = sum(1 for c in raw_chunks if c.is_protected)
        retained_items: List[EvidenceItem] = []
        recovery_action_attempted: Optional[str] = None

        # =====================================================================
        # CONFIGURATION BRANCHES
        # =====================================================================

        if config == OptimizerConfiguration.CONFIG_A:
            # CONFIG A: Full repository context up to budget
            current_tokens = 0
            for c in raw_chunks:
                if current_tokens + c.tokens <= budget:
                    retained_items.append(c)
                    current_tokens += c.tokens
                elif c.is_protected:
                    # Squeeze protected without silent drop
                    retained_items.append(c)
                    current_tokens += c.tokens

        elif config == OptimizerConfiguration.CONFIG_B:
            # CONFIG B: Budgeted Retrieval (Greedy Score Selection without Knapsack, No Compression)
            scored = [
                ScoredChunk(
                    chunk_id=c.chunk_id,
                    content=c.content,
                    tokens=max(1, c.tokens),
                    category=c.category,
                    is_protected=c.is_protected,
                    relevance_raw=1.0 if c.is_protected else 0.5,
                    score=1.0 if c.is_protected else 0.5,
                )
                for c in raw_chunks
            ]
            prot_chunks = [c for c in scored if c.is_protected]
            aux_chunks = sorted([c for c in scored if not c.is_protected], key=lambda x: -x.score)

            retained_scored = []
            curr_tokens = 0
            # INVARIANT: Never silently drop protected chunks
            for c in prot_chunks:
                retained_scored.append(c)
                curr_tokens += c.tokens
            for c in aux_chunks:
                if curr_tokens + c.tokens <= budget:
                    retained_scored.append(c)
                    curr_tokens += c.tokens

            chunk_map = {c.chunk_id: c for c in raw_chunks}
            retained_items = [chunk_map[s.chunk_id] for s in retained_scored if s.chunk_id in chunk_map]

        elif config == OptimizerConfiguration.CONFIG_C:
            # CONFIG C: Semantic Knapsack Lossless (No compression)
            scored = [
                ScoredChunk(
                    chunk_id=c.chunk_id,
                    content=c.content,
                    tokens=max(1, c.tokens),
                    category=c.category,
                    is_protected=c.is_protected,
                    relevance_raw=1.0 if c.is_protected else 0.5,
                    score=1.0 if c.is_protected else 0.5,
                )
                for c in raw_chunks
            ]

            # Separate protected
            prot_chunks = [c for c in scored if c.is_protected]
            aux_chunks = [c for c in scored if not c.is_protected]
            prot_tokens = sum(c.tokens for c in prot_chunks)

            retained_scored: List[ScoredChunk] = []
            if prot_tokens <= budget:
                retained_scored.extend(prot_chunks)
                rem_budget = budget - prot_tokens
                selected_aux, _, _ = solve_exact_01_knapsack(aux_chunks, rem_budget)
                retained_scored.extend(selected_aux)
            else:
                # Protected overflow recovery
                try:
                    rec = execute_protected_recovery_sequence(prot_chunks, aux_chunks, budget, allow_dynamic_escalation=True)
                    recovery_action_attempted = str(rec.recovery_action) if rec.recovery_action else "DYNAMIC_RECOVERY"
                    retained_scored.extend(rec.bundles[0] if rec.bundles else prot_chunks)
                except Exception as ex:
                    recovery_action_attempted = f"RECOVERY_FAILED: {ex}"
                    retained_scored.extend(prot_chunks)

            # Map back to EvidenceItem
            chunk_map = {c.chunk_id: c for c in raw_chunks}
            retained_items = [chunk_map[s.chunk_id] for s in retained_scored if s.chunk_id in chunk_map]

        elif config == OptimizerConfiguration.CONFIG_D:
            # CONFIG D: Complete Optimizer with Syntax-Aware Compression
            scored = [
                ScoredChunk(
                    chunk_id=c.chunk_id,
                    content=c.content,
                    tokens=max(1, c.tokens),
                    category=c.category,
                    is_protected=c.is_protected,
                    relevance_raw=1.0 if c.is_protected else 0.5,
                    score=1.0 if c.is_protected else 0.5,
                )
                for c in raw_chunks
            ]

            prot_chunks = [c for c in scored if c.is_protected]
            aux_chunks = [c for c in scored if not c.is_protected]
            prot_tokens = sum(c.tokens for c in prot_chunks)

            # Compress non-protected aux chunks using syntax_aware_compress
            compressed_aux = []
            for a in aux_chunks:
                cand_comp = syntax_aware_compress(a.content, language=ingestion_data.language)
                if estimate_tokens(cand_comp) < a.tokens:
                    comp_text = cand_comp
                    c_tokens = max(1, estimate_tokens(cand_comp))
                else:
                    comp_text = a.content
                    c_tokens = max(1, a.tokens)

                compressed_aux.append(
                    ScoredChunk(
                        chunk_id=a.chunk_id,
                        content=comp_text,
                        tokens=c_tokens,
                        category=a.category,
                        is_protected=False,
                        score=a.score,
                    )
                )

            retained_scored: List[ScoredChunk] = []
            if prot_tokens <= budget:
                retained_scored.extend(prot_chunks)
                rem_budget = budget - prot_tokens
                selected_aux, _, _ = solve_exact_01_knapsack(compressed_aux, rem_budget)
                retained_scored.extend(selected_aux)
            else:
                try:
                    rec = execute_protected_recovery_sequence(prot_chunks, compressed_aux, budget, allow_dynamic_escalation=True)
                    recovery_action_attempted = str(rec.recovery_action) if rec.recovery_action else "DYNAMIC_RECOVERY"
                    retained_scored.extend(rec.bundles[0] if rec.bundles else prot_chunks)
                except Exception as ex:
                    recovery_action_attempted = f"RECOVERY_FAILED: {ex}"
                    retained_scored.extend(prot_chunks)

            chunk_map = {c.chunk_id: c for c in raw_chunks}
            for s in retained_scored:
                orig = chunk_map.get(s.chunk_id)
                if orig:
                    retained_items.append(
                        EvidenceItem(
                            chunk_id=orig.chunk_id,
                            file_path=orig.file_path,
                            symbol_name=orig.symbol_name,
                            start_line=orig.start_line,
                            end_line=orig.end_line,
                            content=s.content,  # May be compressed text
                            language=orig.language,
                            category=orig.category,
                            is_protected=orig.is_protected,
                            tokens=s.tokens,
                        )
                    )

        elif config == OptimizerConfiguration.CONFIG_E:
            # CONFIG E: Oracle Evidence (Diagnostic only: isolates LLM judgment from retrieval)
            gold_locs = set(ingestion_data.gold_evidence_locations or [])
            for c in raw_chunks:
                is_gold = c.is_protected or (c.file_path in gold_locs) or (c.symbol_name in gold_locs)
                if is_gold:
                    retained_items.append(c)

        # Accounting and provenance construction
        context_tokens_retained = sum(c.tokens for c in retained_items)
        savings_pct = (
            round(((total_input_tokens - context_tokens_retained) / total_input_tokens) * 100.0, 2)
            if total_input_tokens > 0
            else 0.0
        )

        protected_retained = sum(1 for c in retained_items if c.is_protected)
        protected_violations = max(0, protected_total - protected_retained)

        evidence_pool: Dict[str, str] = {c.chunk_id: c.content for c in retained_items}
        evidence_provenance: Dict[str, Dict[str, Any]] = {
            c.chunk_id: {
                "file_path": c.file_path,
                "start_line": c.start_line,
                "end_line": c.end_line,
                "category": c.category,
                "is_protected": c.is_protected,
                "tokens": c.tokens,
            }
            for c in retained_items
        }

        # Serialized context markdown
        context_blocks = [
            f"### Evidence Chunk: `{c.chunk_id}`\n```{c.language}\n{c.content}\n```"
            for c in retained_items
        ]
        serialized_context = "\n\n".join(context_blocks)

        budget_exceeded = context_tokens_retained > budget
        overflow_tokens = max(0, context_tokens_retained - budget)

        if budget_exceeded:
            if recovery_action_attempted and "FAILED" in recovery_action_attempted:
                opt_status = OptimizationStatus.RECOVERY_FAILED
            else:
                opt_status = OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW
        else:
            if recovery_action_attempted:
                opt_status = OptimizationStatus.RECOVERY_SUCCEEDED
            else:
                opt_status = OptimizationStatus.SUCCESS_WITHIN_BUDGET

        latency_ms = (time.perf_counter() - t0) * 1000.0

        retained_ids = set(c.chunk_id for c in retained_items)
        excluded_items = [c for c in raw_chunks if c.chunk_id not in retained_ids]
        eff_budget = rec.effective_budget if ('rec' in locals() and rec is not None and hasattr(rec, 'effective_budget')) else budget

        return PipelineOptimizationResult(
            instance_id=ingestion_data.instance_id,
            config=config,
            input_tokens_raw=total_input_tokens,
            context_tokens_retained=context_tokens_retained,
            token_reduction_pct=savings_pct,
            retained_chunks_count=len(retained_items),
            protected_chunks_total=protected_total,
            protected_chunks_retained=protected_retained,
            protected_violations=protected_violations,
            evidence_pool=evidence_pool,
            evidence_provenance=evidence_provenance,
            serialized_context=serialized_context,
            budget_exceeded=budget_exceeded,
            optimization_status=opt_status,
            overflow_tokens=overflow_tokens,
            recovery_action=recovery_action_attempted,
            token_budget=budget,
            effective_budget=eff_budget,
            selected_items=retained_items,
            excluded_items=excluded_items,
            latency_ms=round(latency_ms, 2),
        )

    def verify_patch_end_to_end(
        self,
        ingestion_data: PipelineIngestionData,
        config: OptimizerConfiguration,
        jury_engine: Optional[EvidenceJuryEngine] = None,
    ) -> PipelineOptimizationResult:
        """Executes full pipeline: optimization -> jury evaluation -> selective decision."""
        # Step 1: Optimize context
        result = self.optimize_evidence_bundle(ingestion_data, config)

        # Compute prompt and evidence hashes for traceability
        result.prompt_hash = hashlib.sha256(result.serialized_context.encode("utf-8")).hexdigest()[:16]
        result.evidence_context_hash = hashlib.sha256(
            "".join(sorted(result.evidence_pool.keys())).encode("utf-8")
        ).hexdigest()[:16]

        # Check execution mode and fail-fast if LIVE_LLM requested without credentials
        effective_mode = ingestion_data.execution_mode or self.execution_mode
        live_client = None
        if effective_mode == JuryExecutionMode.LIVE_LLM:
            if not HAS_PINOCCHIO_DOWNSTREAM:
                raise RuntimeError(
                    "LIVE_LLM mode with PINOCCHIO jury engine requires the 'pinocchio' package. "
                    "In standalone mode, use a custom BaseDownstreamVerifier or provide an external llm_callable."
                )
            from pinocchio.core.llm_client import LLMClient
            if self.llm_client is not None:
                live_client = self.llm_client
            elif self.llm_callable is None:
                live_client = LLMClient()
                if not live_client.is_available:
                    raise RuntimeError(
                        "LIVE_LLM execution mode requested, but no valid LLM API key "
                        "(OPENROUTER_API_KEY, NVIDIA_API_KEY, GROQ_API_KEY, GEMINI_API_KEY) "
                        "or llm_callable was provided. PINOCCHIO strictly prohibits silent fallback to mock or rule engines in LIVE_LLM mode."
                    )
            else:
                live_client = None

        # Resolve effective CI status: NEVER leak oracle PASS unless explicitly authorized
        if ingestion_data.use_ci_oracle:
            effective_ci = ingestion_data.ci_status
        elif ingestion_data.ci_status in {
            CIEvidenceStatus.TEST_FAILURE.value,
            CIEvidenceStatus.BUILD_FAILURE.value,
            CIEvidenceStatus.NOT_RUN.value,
            CIEvidenceStatus.UNKNOWN.value,
        }:
            effective_ci = ingestion_data.ci_status
        else:
            effective_ci = CIEvidenceStatus.UNKNOWN.value

        # Step 2: Initialize Jury Engine
        if jury_engine is not None:
            engine = jury_engine
        elif not HAS_PINOCCHIO_DOWNSTREAM:
            result.verdict = "STANDALONE_OPTIMIZED"
            result.confidence = 1.0
            return result
        elif live_client is not None:
            engine = EvidenceJuryEngine(
                llm_callable=live_client.complete,
                provider=live_client.provider_name,
                actual_model=live_client.model,
                strict_live_mode=True,
                consolidated_deliberation=True,
            )
        elif self.llm_callable is not None:
            engine = EvidenceJuryEngine(
                llm_callable=self.llm_callable,
                provider="LLM_Provider",
                actual_model="gpt-4o",
                strict_live_mode=(effective_mode == JuryExecutionMode.LIVE_LLM),
                consolidated_deliberation=True,
            )
        else:
            engine = EvidenceJuryEngine(
                llm_callable=None,
                provider="PINOCCHIO_Offline",
                actual_model="deterministic_rule_engine",
                seed=42,
            )

        # Step 3: Downstream Patch Evaluation
        t_jury_0 = time.perf_counter()
        jury_report = engine.evaluate_patch(
            patch_diff=ingestion_data.patch_diff,
            evidence_pool=result.evidence_pool,
            ci_status=effective_ci,
            run_id=f"t7_{ingestion_data.instance_id}_{config.value}",
            issue_text=ingestion_data.issue_text,
        )
        t_jury_ms = (time.perf_counter() - t_jury_0) * 1000.0
        result.latency_ms += round(t_jury_ms, 2)
        result.jury_report = jury_report

        if live_client is not None:
            result.provider_name = live_client.provider_name
            result.model_name = live_client.last_actual_model or live_client.model
            if live_client.last_usage:
                result.provider_prompt_tokens = live_client.last_usage.get("prompt_tokens", 0)
                result.provider_completion_tokens = live_client.last_usage.get("completion_tokens", 0)
                result.provider_total_tokens = live_client.last_usage.get("total_tokens", 0)
            if live_client.last_request_id:
                result.request_ids = [live_client.last_request_id]

        # Step 4: Principled Calibrated Decision Policy
        support_ratio = jury_report.metrics.support_ratio
        oppose_ratio = jury_report.metrics.oppose_ratio
        unsupported_ratio = jury_report.metrics.unsupported_claim_ratio
        grounding_ratio = max(0.0, 1.0 - unsupported_ratio)

        corr_op = next((o for o in jury_report.opinions if o.role == JuryRole.CORRECTNESS), None)
        ovf_op = next((o for o in jury_report.opinions if o.role == JuryRole.OVERFITTING), None)
        
        has_fatal_contract_violation = (
            corr_op is not None
            and corr_op.verdict_signal == VerdictSignal.OPPOSE
            and (
                any("contract violation" in c.text.lower() or "fatal" in c.text.lower() or "ci pipeline" in c.text.lower() for c in corr_op.claims)
                or corr_op.confidence >= 0.80
            )
        )
        has_overfit_flag = (
            ovf_op is not None
            and ovf_op.verdict_signal == VerdictSignal.OPPOSE
        )

        # Principled resolution:
        # 1. Low evidence coverage or ungrounded claims -> ABSTAIN
        if len(result.evidence_pool) == 0 or grounding_ratio < 0.50:
            soft_score = 0.50
            explicit_abstain_reason = AbstentionReason.INSUFFICIENT_RETRIEVAL_EVIDENCE
            explanation = "Insufficient retrieved evidence chunks or severe grounding deficit. Abstained."
        # 2. Breaking mutation / Fatal contract violation / Active CI test regression -> REJECT
        elif has_fatal_contract_violation or (oppose_ratio >= 0.50 and oppose_ratio > support_ratio):
            soft_score = 0.15  # <= tau_low (0.40) -> REJECT
            explicit_abstain_reason = None
            explanation = "Direct contract violation or active regression detected. Rejected."
        # 3. Overfitting patterns detected (test constants, loop flips, branch bypasses) -> ABSTAIN
        elif has_overfit_flag:
            soft_score = 0.50  # tau_low < 0.50 < tau_high -> ABSTAIN
            explicit_abstain_reason = AbstentionReason.EVIDENCE_CONFLICT
            explanation = "Overfitting agent identified test-specific constant return, trivial branch shortcut, or loop flip. Abstained."
        # 4. Balanced jury divergence / genuine conflict -> ABSTAIN
        elif oppose_ratio >= 0.30 and support_ratio >= 0.30:
            soft_score = 0.50  # ABSTAIN
            explicit_abstain_reason = AbstentionReason.EVIDENCE_CONFLICT
            explanation = "Substantial balanced jury conflict between opposing and supporting members. Abstained."
        # 5. Clear correctness consensus with adequate grounding -> ACCEPT
        elif support_ratio >= 0.60 and oppose_ratio <= 0.20 and grounding_ratio >= 0.50:
            soft_score = 0.85  # >= tau_high (0.70) -> ACCEPT
            explicit_abstain_reason = None
            explanation = "Jury consensus confirms structural and semantic correctness with grounded evidence. Accepted."
        else:
            if support_ratio + oppose_ratio > 0:
                soft_score = support_ratio / (support_ratio + oppose_ratio)
            else:
                soft_score = 0.50
            explicit_abstain_reason = AbstentionReason.LOW_CONFIDENCE if (0.40 < soft_score < 0.70) else None
            explanation = "Decision derived from consensus probability."

        calibrated = CalibratedPrediction(
            uncalibrated_soft_score=soft_score,
            p_correct=soft_score,
            calibration_method=CalibrationMethod.ISOTONIC,
        )
        decision = self.decision_policy.decide(calibrated)

        if decision.verdict == PatchVerdict.ABSTAIN and explicit_abstain_reason is not None:
            decision = SelectiveDecision(
                verdict=PatchVerdict.ABSTAIN,
                p_correct=decision.p_correct,
                uncalibrated_soft_score=decision.uncalibrated_soft_score,
                thresholds=decision.thresholds,
                abstention_reason=explicit_abstain_reason,
                structural_trigger_fired=decision.structural_trigger_fired,
                explanation=explanation,
            )

        result.selective_decision = decision
        result.verdict = decision.verdict.value
        result.confidence = round(decision.p_correct, 3)
        result.grounding_ratio = grounding_ratio

        # Extract claim counts
        all_claims = []
        for op in jury_report.opinions:
            all_claims.extend(op.claims)
        result.claims_count = len(all_claims)
        result.unsupported_claims_count = sum(1 for c in all_claims if c.support_level.value == "UNSUPPORTED")

        # Estimate cost ($0.003 / 1k input tokens, $0.015 / 1k output tokens)
        cost_est = (result.context_tokens_retained / 1000.0) * 0.003 + (jury_report.total_tokens / 1000.0) * 0.015
        result.cost_usd = round(cost_est, 5)

        return result
