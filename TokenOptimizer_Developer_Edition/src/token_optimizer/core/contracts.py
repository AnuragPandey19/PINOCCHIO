"""PINOCCHIO Intelligent Token Optimizer — Refined Interface Contracts and Data Schemas.

Status: Production Refined (P0 & P1 Audit Fixes Applied)
Key Refinements:
1. Complete validation in HolisticTokenAccounting (non-negativity, exact arithmetic, positive context budget).
2. Strict measurement invariants in EvidenceChunkRecord (token_count > 0, valid line ranges, non-empty tokenizer).
3. First-class RecoveryResult schema ensuring callers receive effective escalated budget and validated sub-bundles.
4. Lossless task-type-aware dynamic allocation matrices.
5. Conservative AST dependency preservation (protecting dynamic dispatch, reflection, callbacks).
6. Exact 0-1 Knapsack & Greedy density solver interface specifications.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Literal, Optional, Protocol, Set, Tuple, runtime_checkable

# =====================================================================
# 1. ENUMS AND TAXONOMIES
# =====================================================================

class TaskType(str, Enum):
    """Categorical classification of patch verification tasks."""
    DEFECT_REPAIR = "defect_repair"              # Classic bug fix with target logic + tests
    REFACTORING = "refactoring"                  # Broad structural changes, callers crucial
    REGRESSION_FIX = "regression_fix"            # Fix for an existing failing test case
    API_CONTRACT_CHANGE = "api_contract_change"  # Public signature / typing modification
    GUARD_INSERTION = "guard_insertion"          # Localized null-check / boundary condition


class EvidenceCategory(str, Enum):
    """Categorical classification of evidence chunks."""
    CHANGED_FUNCTION = "changed_function"      # Directly modified in the patch
    REGRESSION_TEST = "regression_test"        # Test asserting patch behavior
    CORE_DEPENDENCY = "core_dependency"        # Direct callee or type contract
    UNCERTAIN_DEPENDENCY = "uncertain_dep"     # Reflection, dynamic dispatch, callback target
    CALLER_CONTEXT = "caller_context"          # Call site of modified symbol
    DOCUMENTATION = "documentation"            # Docstrings, specs, comments
    AUXILIARY_CONTEXT = "auxiliary_context"    # Retrieved via semantic search
    HISTORY_COMMIT = "history_commit"          # Previous commit/PR log


class PruningReason(str, Enum):
    """Explicit justification recorded whenever a candidate chunk is excluded."""
    EXACT_DUPLICATE = "exact_duplicate"
    OVERLAPPING_INTERVAL = "overlapping_interval_merged"
    STRUCTURAL_SEMANTIC_MERGE = "semantic_and_ast_verified_duplicate"
    LOW_RELEVANCE_SCORE = "relevance_below_threshold"
    AST_UNREFERENCED_BODY = "ast_unreferenced_function_body"
    MMR_REDUNDANCY = "mmr_diversity_penalty_exceeded"
    BUDGET_KNAPSACK_EXCLUDED = "budget_limit_knapsack_excluded"
    COMPRESSION_EXTRACTED = "replaced_by_extractive_signature"


class RecoveryAction(str, Enum):
    """Actions executed during the 4-step protected evidence recovery sequence."""
    PRUNE_NON_PROTECTED = "step1_prune_all_non_protected"
    SPLIT_TARGETED_BUNDLES = "step2_split_into_targeted_sub_bundles"
    REQUEST_LARGER_BUDGET = "step3_request_dynamic_budget_escalation"
    HALT_EXPLICIT_CONFLICT = "step4_halt_explicit_budget_conflict"


class OptimizationStatus(str, Enum):
    """Structured completion status of token optimization operations."""
    SUCCESS_WITHIN_BUDGET = "SUCCESS_WITHIN_BUDGET"
    PROTECTED_EVIDENCE_OVERFLOW = "PROTECTED_EVIDENCE_OVERFLOW"
    RECOVERY_SUCCEEDED = "RECOVERY_SUCCEEDED"
    RECOVERY_FAILED = "RECOVERY_FAILED"
    BUNDLE_SPLIT_REQUIRED = "BUNDLE_SPLIT_REQUIRED"

    # Backward compatibility aliases
    OPTIMAL = "SUCCESS_WITHIN_BUDGET"
    BUDGET_CONSTRAINED = "SUCCESS_WITHIN_BUDGET"
    BUDGET_CONFLICT = "PROTECTED_EVIDENCE_OVERFLOW"
    RECOVERY_ESCALATED = "PROTECTED_EVIDENCE_OVERFLOW"
    RECOVERY_SPLIT_BUNDLES = "BUNDLE_SPLIT_REQUIRED"
    RETRIEVAL_BYPASSED = "retrieval_bypassed_sufficient_evidence"
    RETRIEVAL_EXPANDED = "retrieval_expanded"
    RETRIEVAL_RETRIGGERED_FEEDBACK = "retrieval_retriggered_feedback"
    EARLY_STOPPED = "early_stopped"


# =====================================================================
# 2. HOLISTIC TOKEN ACCOUNTING & REGISTRY SCHEMAS
# =====================================================================

@dataclass(frozen=True)
class HolisticTokenAccounting:
    """Rigorous end-to-end token budget partitioning across all LLM prompt components.
    
    Formula:
        B_model_max = T_system + T_user_intent + T_tools + T_context + T_output_reserve
    Therefore:
        B_context_available = B_model_max - (T_system + T_user_intent + T_tools + T_output_reserve)
    """
    model_name: str
    tokenizer_name: str
    b_model_max: int                   # e.g., 8192 or 128000
    t_system_instructions: int        # Base system prompt tokens
    t_user_intent_and_issue: int       # Issue description and problem prompt
    t_tool_schemas: int                # JSON tool definitions / function schemas
    t_output_reserve: int              # Reserved token headroom for LLM response generation
    b_context_available: int           # Net token budget available for repository context

    @property
    def total_overhead(self) -> int:
        return (
            self.t_system_instructions
            + self.t_user_intent_and_issue
            + self.t_tool_schemas
            + self.t_output_reserve
        )

    def validate(self) -> None:
        """Thorough mathematical and semantic validation of the budget partition."""
        if self.b_model_max <= 0:
            raise ValueError(f"b_model_max must be positive, got {self.b_model_max}")
        if self.t_system_instructions < 0:
            raise ValueError(f"t_system_instructions cannot be negative: {self.t_system_instructions}")
        if self.t_user_intent_and_issue < 0:
            raise ValueError(f"t_user_intent_and_issue cannot be negative: {self.t_user_intent_and_issue}")
        if self.t_tool_schemas < 0:
            raise ValueError(f"t_tool_schemas cannot be negative: {self.t_tool_schemas}")
        if self.t_output_reserve < 0:
            raise ValueError(f"t_output_reserve cannot be negative: {self.t_output_reserve}")

        expected_context = self.b_model_max - self.total_overhead
        if self.b_context_available != expected_context:
            raise ValueError(
                f"Budget arithmetic inconsistency: b_context_available ({self.b_context_available}) "
                f"!= b_model_max ({self.b_model_max}) - overhead ({self.total_overhead})"
            )

        if self.b_context_available <= 0:
            raise ValueError(
                f"Negative or zero context budget: b_model_max ({self.b_model_max}) <= "
                f"overhead ({self.total_overhead})"
            )


@dataclass(frozen=True)
class EvidenceChunkRecord:
    """Immutable audit record representing a single unit of evidence in the registry.
    
    Adheres to PINOCCHIO Rules.md R3.1: Token count is measured, never estimated.
    """
    chunk_id: str                      # Format: "file_path.py::SymbolName::L10-L45"
    repo_url: str
    commit_sha: str
    file_path: str
    start_line: int
    end_line: int
    content: str
    content_hash: str                  # SHA-256 of normalized text
    token_count: int                   # Exact measured tokens
    tokenizer_name: str                # e.g., "cl100k_base"
    category: EvidenceCategory
    is_protected: bool                 # Must-keep flag: immune to lossy drops
    is_uncertain_dependency: bool      # Reflection, dynamic dispatch, callback flag
    retrieval_origin: str              # "patch_diff", "ast_widener", "bm25", "dense_bge"
    bm25_score: float = 0.0
    dense_score: float = 0.0
    rrf_score: float = 0.0
    cross_encoder_score: float = 0.0
    relevance_score: float = 0.0       # Composite normalized relevance S(i)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.token_count <= 0:
            raise ValueError(
                f"Invalid token_count for chunk '{self.chunk_id}': {self.token_count}. "
                f"Measured token counts must be strictly positive (Rule R3.1)."
            )
        if self.start_line < 1:
            raise ValueError(f"Invalid start_line for chunk '{self.chunk_id}': {self.start_line} < 1")
        if self.end_line < self.start_line:
            raise ValueError(
                f"Invalid line range for chunk '{self.chunk_id}': end_line ({self.end_line}) "
                f"< start_line ({self.start_line})"
            )
        if not self.tokenizer_name.strip():
            raise ValueError(f"Empty tokenizer_name for chunk '{self.chunk_id}'")


@dataclass
class DroppedChunkAudit:
    """Audit entry recording why a chunk was dropped, compressed, or merged."""
    chunk_id: str
    file_path: str
    token_count: int
    category: EvidenceCategory
    reason: PruningReason
    score: float
    message: str


@dataclass
class TaskAdaptiveAllocationPlan:
    """Task-specific dynamic budget allocation partitioned across evidence categories."""
    task_type: TaskType
    holistic_budget: HolisticTokenAccounting
    diff_allocation: int
    core_ast_allocation: int
    tests_allocation: int
    dependencies_allocation: int
    auxiliary_allocation: int


@dataclass
class RecoveryResult:
    """Explicit, audit-safe result object for protected evidence recovery."""
    status: OptimizationStatus
    effective_budget: int
    bundles: List[List[EvidenceChunkRecord]]
    recovery_action: Optional[RecoveryAction]
    conflict_reason: Optional[str] = None


@dataclass
class OptimizedContextBundle:
    """The final contract emitted to downstream PINOCCHIO verification stages."""
    bundle_id: str
    instance_id: str
    status: OptimizationStatus
    holistic_accounting: HolisticTokenAccounting
    total_tokens_before: int
    total_tokens_after: int
    token_savings_percentage: float
    retained_chunks: List[EvidenceChunkRecord]
    dropped_audit: List[DroppedChunkAudit]
    protected_chunks_retained: int
    protected_chunks_total: int
    serialized_context: str            # Final assembled prompt string
    token_usage_breakdown: Dict[str, int]
    recovery_action_taken: Optional[RecoveryAction] = None
    sub_bundles: List[str] = field(default_factory=list) # Populated if split into bundles
    effective_budget: int = 0
    warnings: List[str] = field(default_factory=list)


# =====================================================================
# 3. REFINED COMPONENT INTERFACES
# =====================================================================

@runtime_checkable
class TokenCounterProtocol(Protocol):
    """Protocol for exact token measurement."""
    @property
    def name(self) -> str: ...
    def count(self, text: str) -> int: ...
    def encode(self, text: str) -> List[int]: ...


class TaskBudgetAnalyzer(ABC):
    """Analyzes task type, holistic prompt overhead, and sets dynamic category budgets."""
    @abstractmethod
    def analyze_budget(
        self,
        task_type: TaskType,
        holistic_accounting: HolisticTokenAccounting,
        diff_token_count: int,
    ) -> TaskAdaptiveAllocationPlan:
        pass


class RetrievalGate(ABC):
    """Determines whether existing context is sufficient or if Step 2 retrieval is needed.
    
    Supports initial gating (Stage 2) and feedback re-evaluation from Stage 6.
    """
    @abstractmethod
    def evaluate_sufficiency(
        self,
        patch_diff: str,
        ast_context: List[EvidenceChunkRecord],
        threshold: float = 0.65,
    ) -> Tuple[bool, float, str]:
        """Returns (is_sufficient, confidence_score, justification)."""
        pass

    @abstractmethod
    def evaluate_feedback_expansion(
        self,
        remaining_budget: int,
        unresolved_symbols: Set[str],
        current_evidence_score: float,
    ) -> bool:
        """Determines if Stage 6 should trigger a targeted Step 2 retrieval expansion."""
        pass


class DeduplicationEngine(ABC):
    """Two-stage deduplication:
    Stage A: Exact SHA-256 hash match & overlapping interval merge.
    Stage B: Semantic similarity candidate gating followed by AST structural alpha-equivalence.
    """
    @abstractmethod
    def deduplicate(
        self,
        chunks: List[EvidenceChunkRecord],
    ) -> Tuple[List[EvidenceChunkRecord], List[DroppedChunkAudit]]:
        pass


class ASTPruner(ABC):
    """Conservative AST structural pruner.
    
    Safely preserves function/class contracts, and strictly protects uncertain
    dependencies (dynamic dispatch, reflection, callbacks, metaclass hooks).
    """
    @abstractmethod
    def prune_ast(
        self,
        chunks: List[EvidenceChunkRecord],
        target_symbols: Set[str],
        preserve_uncertain: bool = True,
    ) -> Tuple[List[EvidenceChunkRecord], List[DroppedChunkAudit]]:
        pass


class ProtectedEvidenceRecoverySequence(ABC):
    """Explicit 4-step recovery sequence when protected evidence exceeds the available budget."""
    @abstractmethod
    def execute_recovery(
        self,
        protected_chunks: List[EvidenceChunkRecord],
        regular_candidates: List[EvidenceChunkRecord],
        net_budget: int,
        allow_dynamic_escalation: bool = False,
    ) -> RecoveryResult:
        pass


class BudgetController(ABC):
    """Mathematical 0-1 Knapsack budget controller enforcing x_i = 1 for all i in P."""
    @abstractmethod
    def enforce_budget(
        self,
        candidates: List[EvidenceChunkRecord],
        protected_chunks: List[EvidenceChunkRecord],
        plan: TaskAdaptiveAllocationPlan,
        solver_mode: str = "exact",
    ) -> Tuple[List[EvidenceChunkRecord], List[DroppedChunkAudit], Optional[RecoveryResult]]:
        pass


class ContextAssembler(ABC):
    """Serializes the retained evidence into the structured downstream context format."""
    @abstractmethod
    def assemble(
        self,
        instance_id: str,
        retained_chunks: List[EvidenceChunkRecord],
        dropped_audits: List[DroppedChunkAudit],
        plan: TaskAdaptiveAllocationPlan,
        status: OptimizationStatus,
        recovery_result: Optional[RecoveryResult] = None,
    ) -> OptimizedContextBundle:
        pass


class TokenOptimizerOrchestrator(ABC):
    """Master facade coordinating the 8-stage pipeline with feedback and recovery."""
    @abstractmethod
    def optimize(
        self,
        instance_id: str,
        patch_diff: str,
        step1_ast_chunks: List[Any],
        candidate_retrieved_chunks: List[Any],
        holistic_budget: HolisticTokenAccounting,
        task_type: TaskType = TaskType.DEFECT_REPAIR,
    ) -> OptimizedContextBundle:
        pass
