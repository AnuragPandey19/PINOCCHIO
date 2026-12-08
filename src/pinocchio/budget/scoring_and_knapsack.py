"""PINOCCHIO Token Optimizer — Mathematical Scoring Engine & Knapsack Solvers.

Status: Production Refined (P0 & P1 Audit Fixes Applied)
Key Fixes:
1. Exact 0-1 Knapsack DP solver alongside Greedy Density solver with comparison.
2. Safe zero/negative budget handling; strict enforcement of protected evidence invariants.
3. Structured RecoveryResult propagating effective escalated budget and independent sub-bundles.
4. AST alpha-normalization restricted strictly to local bindings; preserving global calls, attributes, constants.
5. Dynamic MMR diversity updates during selection.
6. Explicit validation rejecting non-positive token counts.
"""

from __future__ import annotations

import ast
import collections
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple


class TaskType(str, Enum):
    DEFECT_REPAIR = "defect_repair"
    REFACTORING = "refactoring"
    REGRESSION_FIX = "regression_fix"
    API_CONTRACT_CHANGE = "api_contract_change"
    GUARD_INSERTION = "guard_insertion"


class RecoveryAction(str, Enum):
    PRUNE_NON_PROTECTED = "step1_prune_all_non_protected"
    SPLIT_TARGETED_BUNDLES = "step2_split_into_targeted_sub_bundles"
    REQUEST_LARGER_BUDGET = "step3_request_dynamic_budget_escalation"
    HALT_EXPLICIT_CONFLICT = "step4_halt_explicit_budget_conflict"


# =====================================================================
# CANONICAL FLOATING-POINT COMPARISON POLICY & OPTIMIZATION GOVERNANCE
# =====================================================================

FLOAT_TOLERANCE: float = 1e-9  # Single universal tolerance across all solvers, oracles, and tests
SCORE_QUANTIZATION_SCALE: int = 1_000_000_000  # Default scale Q = 10^9 (1 unit = 1e-9 nano-utility)


class ScoreComparisonPolicy(str, Enum):
    QUANTIZED = "QUANTIZED"  # Deterministic, transitive integer quantization (scale 10^9)
    EXACT = "EXACT"          # IEEE-754 exact float ordering (tolerance for display only)


class SolverAlgorithm(str, Enum):
    EXACT_DP = "EXACT_01_KNAPSACK"
    GREEDY_DENSITY = "GREEDY_DENSITY"
    FPTAS = "FPTAS_APPROXIMATION"


class OptimalityGuarantee(str, Enum):
    GLOBAL_OPTIMUM = "GLOBAL_OPTIMUM"
    APPROXIMATION_BOUNDED = "APPROXIMATION_BOUNDED"
    HEURISTIC_NO_GUARANTEE = "HEURISTIC_NO_GUARANTEE"


class ResourceLimitStatus(str, Enum):
    WITHIN_LIMITS = "WITHIN_LIMITS"
    EXCEEDED_HALTED = "EXCEEDED_HALTED"
    EXCEEDED_APPROXIMATION_PERMITTED = "EXCEEDED_APPROXIMATION_PERMITTED"


@dataclass
class OptimizationPolicy:
    """Explicit governance policy controlling knapsack algorithm selection and safety thresholds."""
    solver_mode: str = "exact"                  # "exact", "greedy", "adaptive"
    allow_approximation: bool = False           # Strict: NEVER silently fallback to heuristic
    max_exact_search_space: int = 500_000       # N * C threshold for exact DP safety halt
    max_exact_capacity: int = 10_000            # Maximum capacity for exact DP
    float_tolerance: float = FLOAT_TOLERANCE    # Universal floating-point comparison tolerance
    score_comparison_policy: ScoreComparisonPolicy = ScoreComparisonPolicy.QUANTIZED
    quantization_scale: Optional[int] = SCORE_QUANTIZATION_SCALE


def quantize_score(score: float, scale: int = SCORE_QUANTIZATION_SCALE) -> int:
    """Deterministic, transitive quantization mapping real scores to integer micro/nanounits.
    
    Partitions the real line into disjoint, well-ordered equivalence classes:
    bin(s) = round(s * scale).
    Guarantees strict transitivity of equality and inequality on Z, restoring
    Bellman's principle of optimal substructure and eliminating floating cycles.
    """
    return int(round(score * scale))


@dataclass
class OptimizationMetadata:
    """Discloses full provenance, algorithm guarantees, and resource status of the optimization run."""
    algorithm_used: SolverAlgorithm
    optimality_guarantee: OptimalityGuarantee
    selection_reason: str
    resource_limit_status: ResourceLimitStatus
    is_approximated: bool
    effective_budget: int
    search_space_nc: int
    float_tolerance: float = FLOAT_TOLERANCE


class ResourceLimitExceededException(Exception):
    """Raised when exact DP search space exceeds safety thresholds and approximation is disallowed."""
    pass


class KnapsackSelectionResult(tuple):
    """3-tuple subclass (selected, dropped, recovery_result) exposing .metadata transparently."""
    def __new__(cls, selected, dropped, recovery_result, metadata=None):
        instance = super().__new__(cls, (selected, dropped, recovery_result))
        instance.selected = selected
        instance.dropped = dropped
        instance.recovery_result = recovery_result
        instance.metadata = metadata
        return instance


def ensure_stable_occurrence_identities(chunks: List[ScoredChunk]) -> List[ScoredChunk]:
    """Generates stable, persistent occurrence identities for chunks lacking them.
    
    If multiple chunks share identical composite attributes, assigns deterministic
    occurrence indices 'occ_000', 'occ_001', etc., based on their input sequence.
    """
    counts: Dict[Tuple[Any, ...], int] = {}
    for c in chunks:
        base_key = (
            c.chunk_id,
            c.tokens,
            round(c.score, 9),
            c.file_path or "",
            c.line_range or (0, 0),
            c.content,
            c.category,
            c.is_protected,
        )
        idx = counts.get(base_key, 0)
        counts[base_key] = idx + 1
        if not c.occurrence_id:
            c.occurrence_id = f"occ_{idx:03d}"
    return chunks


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


@dataclass
class ScoredChunk:
    chunk_id: str
    content: str
    tokens: int
    category: str
    is_protected: bool                     # True if in protected set P
    is_uncertain_dependency: bool = False  # Reflection, dynamic call, callback
    relevance_raw: float = 0.0             # Cross-encoder / RRF score
    embedding: List[float] = field(default_factory=list)
    score: float = 0.0                     # S_i
    density: float = 0.0                   # S_i / tokens
    file_path: Optional[str] = None        # Source file path
    line_range: Optional[Tuple[int, int]] = None  # (start_line, end_line)
    occurrence_id: Optional[str] = None    # Persistent occurrence identifier

    def __post_init__(self) -> None:
        if type(self.tokens) is not int:
            raise TypeError(
                f"Invalid token type for chunk '{self.chunk_id}': {type(self.tokens).__name__}. "
                f"Measured token counts must be integers (Rule R3.1)."
            )
        if self.tokens <= 0:
            raise ValueError(
                f"Invalid token count for chunk '{self.chunk_id}': {self.tokens}. "
                f"Measured token counts must be strictly positive (Rule R3.1)."
            )


@dataclass
class RecoveryResult:
    """Explicit, audit-safe result object for protected evidence overflow recovery."""
    status: OptimizationStatus
    effective_budget: int
    bundles: List[List[ScoredChunk]]
    recovery_action: Optional[RecoveryAction]
    conflict_reason: Optional[str] = None


class BudgetConflictException(Exception):
    """Raised when protected evidence cannot fit in budget after the recovery sequence."""
    pass


# =====================================================================
# 1. TASK-TYPE-AWARE ADAPTIVE BUDGET ALLOCATION
# =====================================================================

class TaskBudgetEngine:
    """Computes categorical allocation percentages conditioned on task type."""

    ALLOCATION_PROFILES: Dict[TaskType, Dict[str, float]] = {
        TaskType.DEFECT_REPAIR: {
            "diff": 0.15,
            "core_ast": 0.25,
            "tests": 0.35,      # High weight on regression tests
            "dependencies": 0.15,
            "auxiliary": 0.10,
        },
        TaskType.REGRESSION_FIX: {
            "diff": 0.10,
            "core_ast": 0.20,
            "tests": 0.45,      # Dominant weight on failing & regression suites
            "dependencies": 0.15,
            "auxiliary": 0.10,
        },
        TaskType.REFACTORING: {
            "diff": 0.25,
            "core_ast": 0.35,
            "tests": 0.15,
            "dependencies": 0.20,  # Callers and cross-module contracts crucial
            "auxiliary": 0.05,
        },
        TaskType.API_CONTRACT_CHANGE: {
            "diff": 0.20,
            "core_ast": 0.30,
            "tests": 0.20,
            "dependencies": 0.25,  # Upstream callers and type definitions crucial
            "auxiliary": 0.05,
        },
        TaskType.GUARD_INSERTION: {
            "diff": 0.30,      # Highly localized diff inspection
            "core_ast": 0.30,
            "tests": 0.25,
            "dependencies": 0.10,
            "auxiliary": 0.05,
        },
    }

    @classmethod
    def allocate(cls, task_type: TaskType, net_context_budget: int) -> Dict[str, int]:
        if net_context_budget <= 0:
            return {"diff": 0, "core_ast": 0, "tests": 0, "dependencies": 0, "auxiliary": 0}
        profile = cls.ALLOCATION_PROFILES.get(task_type, cls.ALLOCATION_PROFILES[TaskType.DEFECT_REPAIR])
        
        # Rigorous rounding: distribute rounding remainder so sum exactly equals net_context_budget
        allocations: Dict[str, int] = {}
        allocated_sum = 0
        categories = list(profile.keys())
        
        for cat in categories[:-1]:
            val = int(net_context_budget * profile[cat])
            allocations[cat] = val
            allocated_sum += val
        
        # Last category absorbs remainder (lossless integer conservation)
        allocations[categories[-1]] = net_context_budget - allocated_sum
        return allocations


# =====================================================================
# 2. TWO-STAGE SEMANTIC DEDUPLICATION (SAFELY SCOPED AST NORMALIZER)
# =====================================================================

class _LocalBindingCollector(ast.NodeVisitor):
    """Identifies only strictly local parameter names and assigned local variables.
    Never collects global names, imported modules, or external functions.
    """
    def __init__(self) -> None:
        self.local_bindings: Set[str] = set()
        self.in_function = False

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if not self.in_function:
            self.in_function = True
            for arg in node.args.args:
                self.local_bindings.add(arg.arg)
            if node.args.vararg:
                self.local_bindings.add(node.args.vararg.arg)
            if node.args.kwarg:
                self.local_bindings.add(node.args.kwarg.arg)
            self.generic_visit(node)
            self.in_function = False
        else:
            self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Name(self, node: ast.Name) -> None:
        if self.in_function and isinstance(node.ctx, ast.Store):
            self.local_bindings.add(node.id)


class _ScopedASTNormalizer(ast.NodeTransformer):
    """Normalizes ONLY identified local bindings for alpha-equivalence checking.
    
    Strictly preserves:
    - Global function calls: validate(x) != authorize(x)
    - Attribute lookups: obj.read() != obj.write()
    - Constants and literals: 10 != 20, "a" != "b"
    - Branch operators: < != <=, == != !=
    - Exception classes: ValueError != TypeError
    """
    def __init__(self, local_bindings: Set[str]) -> None:
        self.local_bindings = local_bindings
        self.mapping: Dict[str, str] = {}
        self.counter = 0

    def _get_mapped_name(self, original_id: str) -> str:
        if original_id not in self.mapping:
            self.mapping[original_id] = f"local_var_{self.counter}"
            self.counter += 1
        return self.mapping[original_id]

    def visit_arg(self, node: ast.arg) -> ast.arg:
        if node.arg in self.local_bindings:
            new_name = self._get_mapped_name(node.arg)
            return ast.copy_location(ast.arg(arg=new_name, annotation=node.annotation), node)
        return node

    def visit_Name(self, node: ast.Name) -> ast.Name:
        # Only rewrite if this identifier is in the verified local bindings set
        if node.id in self.local_bindings:
            new_id = self._get_mapped_name(node.id)
            return ast.copy_location(ast.Name(id=new_id, ctx=node.ctx), node)
        # Global names, builtins, and external function calls remain untouched
        return node


class TwoStageDeduplicator:
    """Two-Stage Deduplication:
    Stage 1: Cosine similarity on embeddings identifies candidate duplicate pairs.
    Stage 2: Strict structural AST equivalence verifying identical semantics while
             strictly rejecting differences in global calls, conditionals, or constants.
    """

    def __init__(self, candidate_sim_threshold: float = 0.90) -> None:
        self.candidate_sim_threshold = candidate_sim_threshold

    @staticmethod
    def _cosine_similarity(v1: List[float], v2: List[float]) -> float:
        if not v1 or not v2 or len(v1) != len(v2):
            return 0.0
        dot = sum(a * b for a, b in zip(v1, v2))
        norm1 = math.sqrt(sum(a * a for a in v1))
        norm2 = math.sqrt(sum(b * b for b in v2))
        if norm1 <= 1e-9 or norm2 <= 1e-9:
            return 0.0
        return dot / (norm1 * norm2)

    @classmethod
    def _verify_ast_structural_equivalence(cls, code1: str, code2: str) -> bool:
        """Parses AST, collects local bindings, and verifies alpha-equivalence.
        Never falls back to fuzzy text matching. Uncertain equivalence returns False.
        """
        try:
            tree1 = ast.parse(code1)
            tree2 = ast.parse(code2)
        except SyntaxError:
            # If code cannot be parsed as valid AST, refuse to merge (retain both)
            return False

        # Collect local bindings for each code snippet
        collector1 = _LocalBindingCollector()
        collector1.visit(tree1)
        collector2 = _LocalBindingCollector()
        collector2.visit(tree2)

        # Normalize only local variables
        norm1 = _ScopedASTNormalizer(collector1.local_bindings).visit(tree1)
        norm2 = _ScopedASTNormalizer(collector2.local_bindings).visit(tree2)

        # Dump full AST structure with field annotations and operators intact
        dump1 = ast.dump(norm1, annotate_fields=True, include_attributes=False)
        dump2 = ast.dump(norm2, annotate_fields=True, include_attributes=False)
        return dump1 == dump2

    def deduplicate(
        self,
        chunks: List[ScoredChunk],
    ) -> Tuple[List[ScoredChunk], List[str]]:
        retained: List[ScoredChunk] = []
        dropped_ids: List[str] = []

        for candidate in chunks:
            if candidate.is_protected:
                retained.append(candidate)
                continue

            is_duplicate = False
            for existing in retained:
                # Stage 1: Embedding similarity candidate signal
                sim = self._cosine_similarity(candidate.embedding, existing.embedding)
                if sim >= self.candidate_sim_threshold:
                    # Stage 2: Structural AST verification (scoped alpha-equivalence)
                    if self._verify_ast_structural_equivalence(candidate.content, existing.content):
                        is_duplicate = True
                        dropped_ids.append(candidate.chunk_id)
                        break

            if not is_duplicate:
                retained.append(candidate)

        return retained, dropped_ids


# =====================================================================
# 3. CONSERVATIVE AST DEPENDENCY PRUNING
# =====================================================================

def should_retain_ast_dependency(
    chunk: ScoredChunk,
    target_symbols: Set[str],
    referenced_symbols: Set[str],
) -> bool:
    """Conservative dependency rule:
    Never drop uncertain dependencies (reflection, dynamic dispatch, callbacks).
    """
    if chunk.is_protected:
        return True

    # Critical rule: Keep uncertain dependencies rather than assuming they are irrelevant
    if chunk.is_uncertain_dependency:
        return True

    # Retain if symbol is explicitly in target or referenced set
    chunk_symbol = chunk.chunk_id.split("::")[-1] if "::" in chunk.chunk_id else ""
    if chunk_symbol in target_symbols or chunk_symbol in referenced_symbols:
        return True

    return False


# =====================================================================
# 4. TOKEN SCORING ENGINE (S_i Formulation & Dynamic Diversity)
# =====================================================================

class TokenScoringEngine:
    """Calculates S_i = alpha*R_i + beta*E_i + gamma*D_i - delta*C_i."""

    def __init__(
        self,
        alpha: float = 0.40,
        beta: float = 0.35,
        gamma: float = 0.15,
        delta: float = 0.10,
        reference_token_size: int = 1000,
    ) -> None:
        self.alpha = alpha
        self.beta = beta
        self.gamma = gamma
        self.delta = delta
        self.reference_token_size = reference_token_size

        self.category_priors: Dict[str, float] = {
            "changed_function": 1.00,
            "regression_test": 0.90,
            "core_dependency": 0.75,
            "uncertain_dep": 0.70,     # Elevated prior for dynamic/uncertain dependencies
            "caller_context": 0.60,
            "auxiliary_context": 0.35,
            "history_commit": 0.25,
            "documentation": 0.15,
            # v4: the labels the evidence extractor really uses (retrieve/labels.py). In v3 none of
            # them was in this table, so every chunk got the 0.35 default and E said nothing.
            "diff_gold": 1.00,      # the changed function (protected, so this is for completeness)
            "test_gold": 0.90,      # a test of the change (protected)
            "test_related": 0.90,   # a test the diff touches that did not fit the protected limit
            "hop1_core": 0.75,      # same file as the change, or calls a changed function
            "test_aux": 0.35,       # another test
            "hop2_helper": 0.35,    # other repository code
        }

    def compute_marginal_diversity(
        self,
        candidate_embedding: List[float],
        selected_embeddings: List[List[float]],
    ) -> float:
        if not selected_embeddings or not candidate_embedding:
            return 1.0
        max_sim = max(
            TwoStageDeduplicator._cosine_similarity(candidate_embedding, s)
            for s in selected_embeddings
        )
        return max(0.0, 1.0 - max_sim)

    def compute_token_cost_penalty(self, tokens: int) -> float:
        t = max(1, tokens)
        return min(1.0, math.log(1.0 + t) / math.log(1.0 + self.reference_token_size))

    def score_single_chunk(
        self,
        chunk: ScoredChunk,
        min_r: float,
        r_range: float,
        selected_embeddings: List[List[float]],
    ) -> None:
        if chunk.is_protected:
            chunk.score = 10000.0
            chunk.density = chunk.score / chunk.tokens
            return

        norm_r = max(0.0, min(1.0, (chunk.relevance_raw - min_r) / r_range))
        e_i = self.category_priors.get(chunk.category, 0.35)
        d_i = self.compute_marginal_diversity(chunk.embedding, selected_embeddings)
        c_i = self.compute_token_cost_penalty(chunk.tokens)

        s_i = (self.alpha * norm_r) + (self.beta * e_i) + (self.gamma * d_i) - (self.delta * c_i)
        chunk.score = max(0.01, s_i)
        chunk.density = chunk.score / chunk.tokens

    def score_chunks(
        self,
        candidates: List[ScoredChunk],
        selected_seeds: Optional[List[ScoredChunk]] = None,
    ) -> None:
        """Computes S_i and density S_i / T_i for candidate chunks."""
        selected_embs = [s.embedding for s in (selected_seeds or []) if s.embedding]

        raw_relevances = [c.relevance_raw for c in candidates if not c.is_protected]
        min_r = min(raw_relevances) if raw_relevances else 0.0
        max_r = max(raw_relevances) if raw_relevances else 1.0
        r_range = max_r - min_r if (max_r - min_r) > 1e-9 else 1.0

        for c in candidates:
            self.score_single_chunk(c, min_r, r_range, selected_embs)


# =====================================================================
# 5. PROTECTED EVIDENCE RECOVERY SEQUENCE
# =====================================================================

def execute_protected_recovery_sequence(
    protected_chunks: List[ScoredChunk],
    regular_candidates: List[ScoredChunk],
    net_budget: int,
    allow_dynamic_escalation: bool = False,
    escalation_headroom: int = 4000,
) -> RecoveryResult:
    """Explicit 4-step recovery sequence for protected evidence:
    1. Prune all non-protected candidates to zero.
    2. Split evidence into targeted sub-bundles (each strictly <= net_budget).
    3. Request a larger budget if allowed, returning the effective escalated budget.
    4. Otherwise halt with an explicit BUDGET_CONFLICT error.
    """
    protected_tokens = sum(c.tokens for c in protected_chunks)

    if net_budget <= 0:
        if protected_tokens > 0:
            raise BudgetConflictException(
                f"CRITICAL BUDGET CONFLICT: Context budget is zero or negative ({net_budget} tokens) "
                f"while {len(protected_chunks)} protected chunks ({protected_tokens} tokens) exist. "
                f"Refusing silent truncation!"
            )
        return RecoveryResult(
            status=OptimizationStatus.BUDGET_CONSTRAINED,
            effective_budget=0,
            bundles=[[]],
            recovery_action=None,
        )

    # Step 1: Check if protected evidence fits alone
    if protected_tokens <= net_budget:
        return RecoveryResult(
            status=OptimizationStatus.BUDGET_CONSTRAINED,
            effective_budget=net_budget,
            bundles=[protected_chunks],
            recovery_action=RecoveryAction.PRUNE_NON_PROTECTED,
        )

    # Step 2: Attempt splitting into multiple independent sub-bundles,
    # ensuring EVERY sub-bundle strictly respects net_budget
    sub_bundles: List[List[ScoredChunk]] = []
    current_bundle: List[ScoredChunk] = []
    current_tokens = 0
    single_chunk_exceeds = False

    for c in protected_chunks:
        if c.tokens > net_budget:
            single_chunk_exceeds = True
            break
        if current_tokens + c.tokens <= net_budget:
            current_bundle.append(c)
            current_tokens += c.tokens
        else:
            if current_bundle:
                sub_bundles.append(current_bundle)
            current_bundle = [c]
            current_tokens = c.tokens
    if current_bundle and not single_chunk_exceeds:
        sub_bundles.append(current_bundle)

    if not single_chunk_exceeds and len(sub_bundles) > 1 and sum(len(b) for b in sub_bundles) == len(protected_chunks):
        return RecoveryResult(
            status=OptimizationStatus.RECOVERY_SPLIT_BUNDLES,
            effective_budget=net_budget,
            bundles=sub_bundles,
            recovery_action=RecoveryAction.SPLIT_TARGETED_BUNDLES,
        )

    # Step 3: Request dynamic budget escalation if permitted
    if allow_dynamic_escalation:
        escalated_budget = net_budget + escalation_headroom
        if protected_tokens <= escalated_budget:
            return RecoveryResult(
                status=OptimizationStatus.RECOVERY_ESCALATED,
                effective_budget=escalated_budget,
                bundles=[protected_chunks],
                recovery_action=RecoveryAction.REQUEST_LARGER_BUDGET,
            )

    # Step 4: Halt with an explicit, un-ignorable budget conflict
    raise BudgetConflictException(
        f"CRITICAL BUDGET CONFLICT: Protected evidence ({protected_tokens} tokens) "
        f"exceeds net budget ({net_budget} tokens). Refusing silent truncation! "
        f"Recovery sequence exhausted (single chunk oversized: {single_chunk_exceeds}, "
        f"escalation allowed: {allow_dynamic_escalation})."
    )


# =====================================================================
# 6. EXACT 0-1 KNAPSACK & GREEDY DENSITY SOLVERS
# =====================================================================

def _chunk_tier3_key(c: ScoredChunk) -> Tuple[str, str, str, Tuple[int, int], str]:
    """Complete canonical tie-break key for Tier-3 comparison.
    
    Tie-breaking hierarchy for identical chunk_ids:
    1. chunk_id (lexicographical string)
    2. occurrence_id (lexicographical string, e.g. 'occ_000', 'occ_001')
    3. normalized file_path (lexicographical string)
    4. line_range (tuple of (start_line, end_line))
    5. content (lexicographical string)
    """
    fp = getattr(c, "file_path", None) or ""
    norm_fp = str(fp).replace("\\", "/").strip()
    if norm_fp.startswith("./"):
        norm_fp = norm_fp[2:]
    lr = getattr(c, "line_range", None) or (0, 0)
    occ = getattr(c, "occurrence_id", None) or ""
    return (c.chunk_id, occ, norm_fp, lr, c.content)


def _chunk_stable_key(c: ScoredChunk) -> Tuple[Any, ...]:
    """Stable deterministic sort key for chunks, independent of memory address id(c).
    
    Tie-breaking hierarchy:
    1. chunk_id (lexicographical)
    2. occurrence_id (lexicographical)
    3. tokens (ascending)
    4. score (descending)
    5. file_path (lexicographical, normalized)
    6. line_range (tuple, ascending)
    7. content (lexicographical)
    8. category (lexicographical)
    9. is_protected (descending: protected first)
    """
    fp = getattr(c, "file_path", None) or ""
    norm_fp = str(fp).replace("\\", "/").strip()
    if norm_fp.startswith("./"):
        norm_fp = norm_fp[2:]
    lr = getattr(c, "line_range", None) or (0, 0)
    occ = getattr(c, "occurrence_id", None) or ""
    return (
        c.chunk_id,
        occ,
        c.tokens,
        -round(c.score, 9),
        norm_fp,
        lr,
        c.content,
        c.category,
        -int(c.is_protected),
    )


def _chunk_greedy_sort_key(c: ScoredChunk) -> Tuple[Any, ...]:
    """Stable deterministic sort key for greedy density knapsack, independent of id(c)."""
    fp = getattr(c, "file_path", None) or ""
    norm_fp = str(fp).replace("\\", "/").strip()
    if norm_fp.startswith("./"):
        norm_fp = norm_fp[2:]
    lr = getattr(c, "line_range", None) or (0, 0)
    occ = getattr(c, "occurrence_id", None) or ""
    return (
        -round(c.density, 9),
        -round(c.score, 9),
        c.tokens,
        c.chunk_id,
        occ,
        norm_fp,
        lr,
        c.content,
        c.category,
        -int(c.is_protected),
    )


def _is_better_knapsack_solution(
    u1: float, w1: int, keys1: Tuple[Any, ...],
    u2: float, w2: int, keys2: Tuple[Any, ...],
    tol: float = FLOAT_TOLERANCE,
) -> bool:
    """3-Tier Objective comparison:
    1. Maximize utility (higher u is better)
    2. Minimize weight (lower w is better)
    3. Lexicographical chunk keys (smaller sorted tuple is better)
    """
    diff = u1 - u2
    if diff > tol:
        return True
    if diff < -tol:
        return False
    if w1 < w2:
        return True
    if w1 > w2:
        return False
    return keys1 < keys2


def solve_exact_01_knapsack(
    items: List[ScoredChunk],
    capacity: int,
    tol: float = FLOAT_TOLERANCE,
    quantization_scale: Optional[int] = None,
) -> Tuple[List[ScoredChunk], List[ScoredChunk], float]:
    """Exact 0-1 Knapsack Solver via Dynamic Programming with 3-Tier Deterministic Objective.
    
    Optimization Invariant (3-Tier):
    1. Maximize total utility sum(S_i * x_i).
    2. Minimize total token consumption sum(T_i * x_i) among equal-utility solutions.
    3. Select the lexicographically smallest sorted canonical key sequence among remaining ties.
    
    Transitive Objective & Quantization:
    If `quantization_scale` is provided (e.g. 1_000_000_000), maps real scores to integer micro/nanounits:
    U_i = round(S_i * quantization_scale). Integer arithmetic in Z guarantees strict transitivity
    and unconditionally validates Bellman's principle of optimal substructure.
    If `quantization_scale` is None, uses floating tolerance comparison with parameter `tol`.
    
    Raises:
        TypeError: If capacity or any chunk token count is not a strictly integer type.
        ValueError: If capacity < 0 or any chunk token count <= 0.
        
    Returns:
        (selected_items, dropped_items, optimal_total_value)
    """
    if type(capacity) is not int:
        raise TypeError(f"Knapsack capacity must be an integer, got {type(capacity).__name__}: {capacity}")
    if capacity < 0:
        raise ValueError(f"Knapsack capacity must be non-negative (>= 0), got {capacity}")

    for item in items:
        if type(item.tokens) is not int:
            raise TypeError(f"Item '{item.chunk_id}' token count must be an integer, got {type(item.tokens).__name__}: {item.tokens}")
        if item.tokens <= 0:
            raise ValueError(f"Item '{item.chunk_id}' token count must be strictly positive (> 0), got {item.tokens}")

    if capacity == 0 or not items:
        return [], list(items), 0.0

    # Ensure stable occurrence identities for items lacking occurrence_id
    ensure_stable_occurrence_identities(items)

    # Filter out items with non-positive score or oversized tokens
    valid_items = [it for it in items if it.score > 0 and it.tokens <= capacity]
    if not valid_items:
        return [], list(items), 0.0

    # Canonical initial ordering of items for consistent DP iteration using stable key (NO id(c))
    sorted_items = sorted(valid_items, key=_chunk_stable_key)

    if quantization_scale is not None and quantization_scale > 0:
        # =====================================================================
        # DETERMINISTIC TRANSITIVE INTEGER QUANTIZATION DP ENGINE
        # =====================================================================
        dp_qscore: List[int] = [0] * (capacity + 1)
        dp_weight: List[int] = [0] * (capacity + 1)
        dp_indices: List[Tuple[int, ...]] = [()] * (capacity + 1)

        for item_idx, item in enumerate(sorted_items):
            t = item.tokens
            qs = quantize_score(item.score, quantization_scale)

            for w in range(capacity, t - 1, -1):
                cand_score = dp_qscore[w - t] + qs

                # Tier 1: Candidate has strictly lower integer utility
                if cand_score < dp_qscore[w]:
                    continue

                cand_weight = dp_weight[w - t] + t

                # Tier 1: Candidate has strictly higher integer utility
                if cand_score > dp_qscore[w]:
                    dp_qscore[w] = cand_score
                    dp_weight[w] = cand_weight
                    dp_indices[w] = dp_indices[w - t] + (item_idx,)
                    continue

                # Tier 2: Tied integer utility -> minimize token consumption
                if cand_weight < dp_weight[w]:
                    dp_qscore[w] = cand_score
                    dp_weight[w] = cand_weight
                    dp_indices[w] = dp_indices[w - t] + (item_idx,)
                    continue

                if cand_weight > dp_weight[w]:
                    continue

                # Tier 3: Tied integer utility and tied weight -> lexicographical canonical keys
                cand_keys = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[w - t] + (item_idx,)))
                curr_keys = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[w]))

                if cand_keys < curr_keys:
                    dp_qscore[w] = cand_score
                    dp_weight[w] = cand_weight
                    dp_indices[w] = dp_indices[w - t] + (item_idx,)

        # Find global best state across all w in [0, capacity]
        best_w = 0
        for w in range(1, capacity + 1):
            if dp_qscore[w] > dp_qscore[best_w]:
                best_w = w
            elif dp_qscore[w] == dp_qscore[best_w]:
                if dp_weight[w] < dp_weight[best_w]:
                    best_w = w
                elif dp_weight[w] == dp_weight[best_w]:
                    keys_w = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[w]))
                    keys_best = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[best_w]))
                    if keys_w < keys_best:
                        best_w = w

        selected_indices = set(dp_indices[best_w])
        selected = [sorted_items[idx] for idx in dp_indices[best_w]]
        optimal_val = round(sum(c.score for c in selected), 9)

        dropped_from_sorted = [sorted_items[idx] for idx in range(len(sorted_items)) if idx not in selected_indices]
        invalid_items = [it for it in items if it.score <= 0 or it.tokens > capacity]
        dropped = dropped_from_sorted + invalid_items

        return selected, dropped, optimal_val

    # =====================================================================
    # FLOATING-POINT COMPARISON DP ENGINE (tol-based)
    # =====================================================================
    dp_score: List[float] = [0.0] * (capacity + 1)
    dp_weight: List[int] = [0] * (capacity + 1)
    dp_indices: List[Tuple[int, ...]] = [()] * (capacity + 1)

    for item_idx, item in enumerate(sorted_items):
        t = item.tokens
        s = item.score

        for w in range(capacity, t - 1, -1):
            cand_score = dp_score[w - t] + s
            score_diff = cand_score - dp_score[w]

            # Tier 1: Candidate has strictly lower utility
            if score_diff < -tol:
                continue

            cand_weight = dp_weight[w - t] + t

            # Tier 1: Candidate has strictly higher utility
            if score_diff > tol:
                dp_score[w] = cand_score
                dp_weight[w] = cand_weight
                dp_indices[w] = dp_indices[w - t] + (item_idx,)
                continue

            # Scores are equal within tolerance: Tier 2 (weight)
            if cand_weight < dp_weight[w]:
                dp_score[w] = cand_score
                dp_weight[w] = cand_weight
                dp_indices[w] = dp_indices[w - t] + (item_idx,)
                continue

            if cand_weight > dp_weight[w]:
                continue

            # Exact score and weight tie: Tier 3 (lexicographical chunk keys)
            cand_keys = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[w - t] + (item_idx,)))
            curr_keys = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[w]))

            if cand_keys < curr_keys:
                dp_score[w] = cand_score
                dp_weight[w] = cand_weight
                dp_indices[w] = dp_indices[w - t] + (item_idx,)

    # Find the global best state across all w in [0, capacity]
    best_w = 0
    for w in range(1, capacity + 1):
        diff = dp_score[w] - dp_score[best_w]
        if diff > tol:
            best_w = w
        elif abs(diff) <= tol:
            if dp_weight[w] < dp_weight[best_w]:
                best_w = w
            elif dp_weight[w] == dp_weight[best_w]:
                keys_w = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[w]))
                keys_best = tuple(sorted(_chunk_tier3_key(sorted_items[i]) for i in dp_indices[best_w]))
                if keys_w < keys_best:
                    best_w = w

    selected_indices = set(dp_indices[best_w])
    selected = [sorted_items[idx] for idx in dp_indices[best_w]]
    optimal_val = round(dp_score[best_w], 9)

    # Reconstruct dropped items safely preserving all instances without id(c)
    dropped_from_sorted = [sorted_items[idx] for idx in range(len(sorted_items)) if idx not in selected_indices]
    invalid_items = [it for it in items if it.score <= 0 or it.tokens > capacity]
    dropped = dropped_from_sorted + invalid_items

    return selected, dropped, optimal_val


def solve_greedy_density_knapsack(
    items: List[ScoredChunk],
    capacity: int,
    scoring_engine: Optional[TokenScoringEngine] = None,
    protected_seeds: Optional[List[ScoredChunk]] = None,
    recalculate_scores: bool = False,
) -> Tuple[List[ScoredChunk], List[ScoredChunk], float]:
    """Greedy Density-Based Knapsack Approximation with optional Dynamic MMR Re-scoring.
    
    Dynamically updates marginal diversity against all currently selected items if scoring_engine
    is provided and recalculate_scores is True. Otherwise, selects greedily by density (S_i / T_i)
    with 3-tier secondary tie-breaking.
    
    Raises:
        TypeError: If capacity or any chunk token count is not a strictly integer type.
        ValueError: If capacity < 0 or any chunk token count <= 0.
    """
    if type(capacity) is not int:
        raise TypeError(f"Knapsack capacity must be an integer, got {type(capacity).__name__}: {capacity}")
    if capacity < 0:
        raise ValueError(f"Knapsack capacity must be non-negative (>= 0), got {capacity}")

    for item in items:
        if type(item.tokens) is not int:
            raise TypeError(f"Item '{item.chunk_id}' token count must be an integer, got {type(item.tokens).__name__}: {item.tokens}")
        if item.tokens <= 0:
            raise ValueError(f"Item '{item.chunk_id}' token count must be strictly positive (> 0), got {item.tokens}")

    if capacity <= 0 or not items:
        return [], list(items), 0.0

    selected_embs = [s.embedding for s in (protected_seeds or []) if s.embedding]
    remaining_capacity = capacity
    available = list(items)
    selected: List[ScoredChunk] = []
    dropped: List[ScoredChunk] = []

    # Ensure density is initialized
    for item in available:
        if item.density <= 0 and item.tokens > 0:
            item.density = item.score / item.tokens

    if recalculate_scores and scoring_engine is not None:
        raw_relevances = [c.relevance_raw for c in items if not c.is_protected]
        min_r = min(raw_relevances) if raw_relevances else 0.0
        max_r = max(raw_relevances) if raw_relevances else 1.0
        r_range = max_r - min_r if (max_r - min_r) > 1e-9 else 1.0

        while available:
            # Re-score available items dynamically with updated selected_embs (dynamic MMR)
            for item in available:
                scoring_engine.score_single_chunk(item, min_r, r_range, selected_embs)

            # Sort by density with 3-tier tie-breaking
            available.sort(key=_chunk_greedy_sort_key)
            best = available.pop(0)

            if best.tokens <= remaining_capacity and best.score > 0:
                selected.append(best)
                remaining_capacity -= best.tokens
                if best.embedding:
                    selected_embs.append(best.embedding)
            else:
                dropped.append(best)
    else:
        # Standard Greedy 0-1 Knapsack heuristic with 3-tier secondary tie-breaking
        available.sort(key=_chunk_greedy_sort_key)
        for item in available:
            if item.tokens <= remaining_capacity and item.score > 0:
                selected.append(item)
                remaining_capacity -= item.tokens
            else:
                dropped.append(item)

    total_val = sum(c.score for c in selected)
    return selected, dropped, total_val


# =====================================================================
# 7. UNIFIED SELECTION ENTRYPOINT WITH PROTECTED INVARIANT
# =====================================================================

def solve_knapsack_with_protected_set(
    candidates: List[ScoredChunk],
    net_budget: int,
    solver_mode: str = "exact",  # "exact", "greedy", "adaptive"
    allow_dynamic_escalation: bool = False,
    scoring_engine: Optional[TokenScoringEngine] = None,
    policy: Optional[OptimizationPolicy] = None,
) -> KnapsackSelectionResult:
    """Formal mathematical selection guaranteeing x_i = 1 for all i in P with transparent policy governance.
    
    Returns a KnapsackSelectionResult (subclass of 3-tuple: (retained, dropped, recovery_result))
    which allows backward-compatible 3-tuple unpacking while exposing .metadata.
    """
    if type(net_budget) is not int:
        raise TypeError(f"Net budget must be an integer, got {type(net_budget).__name__}: {net_budget}")
    if net_budget < 0:
        raise ValueError(f"Net budget must be non-negative (>= 0), got {net_budget}")

    for c in candidates:
        if type(c.tokens) is not int:
            raise TypeError(f"Candidate chunk '{c.chunk_id}' token count must be an integer, got {type(c.tokens).__name__}: {c.tokens}")
        if c.tokens <= 0:
            raise ValueError(f"Candidate chunk '{c.chunk_id}' token count must be strictly positive (> 0), got {c.tokens}")

    pol = policy or OptimizationPolicy(solver_mode=solver_mode)
    protected = [c for c in candidates if c.is_protected]
    regular = [c for c in candidates if not c.is_protected]
    protected_tokens = sum(c.tokens for c in protected)

    # Invariant: If net_budget <= 0 or protected tokens exceed budget, execute recovery ladder
    if net_budget <= 0 or protected_tokens > net_budget:
        recovery_result = execute_protected_recovery_sequence(
            protected_chunks=protected,
            regular_candidates=regular,
            net_budget=net_budget,
            allow_dynamic_escalation=allow_dynamic_escalation,
        )
        metadata = OptimizationMetadata(
            algorithm_used=SolverAlgorithm.EXACT_DP,
            optimality_guarantee=OptimalityGuarantee.GLOBAL_OPTIMUM,
            selection_reason="Protected evidence recovery ladder executed.",
            resource_limit_status=ResourceLimitStatus.WITHIN_LIMITS,
            is_approximated=False,
            effective_budget=recovery_result.effective_budget,
            search_space_nc=len(regular) * max(0, net_budget - protected_tokens),
            float_tolerance=pol.float_tolerance,
        )
        return KnapsackSelectionResult(protected, regular, recovery_result, metadata=metadata)

    # Score regular candidates with protected seeds
    engine = scoring_engine or TokenScoringEngine()
    engine.score_chunks(regular, selected_seeds=protected)

    remaining_budget = net_budget - protected_tokens
    search_space = len(regular) * remaining_budget

    # Transparent Policy Evaluation
    if pol.solver_mode == "exact":
        if search_space > pol.max_exact_search_space or remaining_budget > pol.max_exact_capacity:
            if not pol.allow_approximation:
                raise ResourceLimitExceededException(
                    f"RESOURCE LIMIT EXCEEDED: Search space (N*C = {search_space}) exceeds threshold "
                    f"({pol.max_exact_search_space}) or capacity ({remaining_budget} > {pol.max_exact_capacity}). "
                    f"Refusing silent fallback to greedy approximation! Set allow_approximation=True to permit."
                )
            # User explicitly allowed approximation
            selected_reg, dropped_reg, _ = solve_greedy_density_knapsack(
                regular, remaining_budget, engine, protected_seeds=protected, recalculate_scores=True
            )
            metadata = OptimizationMetadata(
                algorithm_used=SolverAlgorithm.GREEDY_DENSITY,
                optimality_guarantee=OptimalityGuarantee.HEURISTIC_NO_GUARANTEE,
                selection_reason=f"Exact DP threshold exceeded ({search_space} > {pol.max_exact_search_space}); approximation explicitly permitted.",
                resource_limit_status=ResourceLimitStatus.EXCEEDED_APPROXIMATION_PERMITTED,
                is_approximated=True,
                effective_budget=net_budget,
                search_space_nc=search_space,
                float_tolerance=pol.float_tolerance,
            )
        else:
            selected_reg, dropped_reg, _ = solve_exact_01_knapsack(regular, remaining_budget, tol=pol.float_tolerance)
            metadata = OptimizationMetadata(
                algorithm_used=SolverAlgorithm.EXACT_DP,
                optimality_guarantee=OptimalityGuarantee.GLOBAL_OPTIMUM,
                selection_reason="Exact 0/1 DP solver within safety limits.",
                resource_limit_status=ResourceLimitStatus.WITHIN_LIMITS,
                is_approximated=False,
                effective_budget=net_budget,
                search_space_nc=search_space,
                float_tolerance=pol.float_tolerance,
            )
    else:
        # Explicit greedy mode requested
        selected_reg, dropped_reg, _ = solve_greedy_density_knapsack(
            regular, remaining_budget, engine, protected_seeds=protected, recalculate_scores=True
        )
        metadata = OptimizationMetadata(
            algorithm_used=SolverAlgorithm.GREEDY_DENSITY,
            optimality_guarantee=OptimalityGuarantee.HEURISTIC_NO_GUARANTEE,
            selection_reason="Greedy density heuristic explicitly requested by caller.",
            resource_limit_status=ResourceLimitStatus.WITHIN_LIMITS,
            is_approximated=True,
            effective_budget=net_budget,
            search_space_nc=search_space,
            float_tolerance=pol.float_tolerance,
        )

    return KnapsackSelectionResult(protected + selected_reg, dropped_reg, None, metadata=metadata)
