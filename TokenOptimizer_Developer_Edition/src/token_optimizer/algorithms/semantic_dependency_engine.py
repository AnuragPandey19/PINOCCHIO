"""PINOCCHIO Token Optimizer — Semantic Dependency Engine & Three-Tier Graph Resolver (TS9).

Implements:
1. Three-Tier Dependency Model:
   - Tier 1 (Resolved): Target symbol or module unambiguously resolved via static AST bindings.
   - Tier 2 (Inferred): Probable target inferred via receiver heuristics, alias mappings, or structural types.
   - Tier 3 (Unresolved): Dynamic calls, eval(), reflection, ambiguous dispatch. Hard safety protection.
2. Dual-Dimension Scoring Model:
   - Separates Resolution Confidence R(e) from Dependency Importance I(e) and Protection Risk P(e).
   - Priority(e) = alpha * R(e) + beta * I(e) + gamma * P(e) - delta * C(e).
   - Tier 3 edges maintain hard non-negotiable protection priority (P(e) = 1.0).
3. Multi-Hop Transitive Dependency Traversal:
   - Traverses call and import graphs up to depth >= 3 with cycle detection and provenance tracking.
4. Token-Weighted Evidence Purity Accounting:
   - Purity = (Gold Core Tokens / Total Retained Context Tokens) * 100%.
   - Retention Overhead = (Protected Non-Gold Tokens / Total Retained Context Tokens) * 100%.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple


from token_optimizer.algorithms.scoring_and_knapsack import (
    BudgetConflictException,
    OptimizationStatus,
    RecoveryAction,
    RecoveryResult,
    ScoredChunk,
    TokenScoringEngine,
    execute_protected_recovery_sequence,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
)


class DependencyTier(str, Enum):
    """Three-tier classification for dependency relationships."""
    TIER1_RESOLVED = "tier1_resolved"      # Target definition identified through syntax and imports
    TIER2_INFERRED = "tier2_inferred"      # Probable target inferred from receiver, alias, or heuristics
    TIER3_UNRESOLVED = "tier3_unresolved"  # Dynamic, reflection, computed property, or missing definition


@dataclass
class SemanticDependencyEdge:
    """Directed dependency invocation edge with provenance and multi-dimensional scoring."""
    caller_symbol: Optional[str]
    callee_name: str
    source_file: str
    target_file: Optional[str] = None
    target_symbol: Optional[str] = None
    callee_receiver: Optional[str] = None
    tier: DependencyTier = DependencyTier.TIER1_RESOLVED
    resolution_confidence: float = 1.0  # R(e): How certain are we that this points to the target?
    dependency_importance: float = 1.0  # I(e): How damaging would it be to omit this dependency?
    protection_priority: float = 0.0    # P(e): Risk priority (1.0 for Tier 3 unresolved calls)
    token_cost: int = 100               # C(e): Token footprint of target chunk
    hop_depth: int = 1
    provenance_chain: List[str] = field(default_factory=list)
    is_cycle: bool = False

    def compute_priority(
        self,
        alpha: float = 0.35,  # Resolution confidence weight
        beta: float = 0.35,   # Dependency importance weight
        gamma: float = 0.20,  # Protection priority weight
        delta: float = 0.10,  # Token cost penalty weight
    ) -> float:
        """Calculates Priority(e) = alpha*R + beta*I + gamma*P - delta*C_norm.
        
        Hard safety rule: Tier 3 unresolved calls always return maximum protection priority.
        """
        if self.tier == DependencyTier.TIER3_UNRESOLVED:
            return 1.0 + gamma  # Hard immunity from deletion

        c_norm = min(1.0, self.token_cost / 1000.0)
        return (
            alpha * self.resolution_confidence +
            beta * self.dependency_importance +
            gamma * self.protection_priority -
            delta * c_norm
        )


@dataclass
class MultiHopDependencyNode:
    """Node in the multi-hop dependency graph representing a file or symbol chunk."""
    chunk_id: str
    file_path: str
    content: str
    tokens: int
    category: str
    is_protected: bool = False
    outgoing_edges: List[SemanticDependencyEdge] = field(default_factory=list)


def _normalize_dependency_path(p: Optional[str]) -> str:
    """Normalizes file paths across OS platforms and relative prefixes."""
    if not p:
        return ""
    norm = str(p).replace("\\", "/").strip()
    if norm.startswith("./"):
        norm = norm[2:]
    return norm


class MultiHopDependencyGraph:
    """Manages multi-hop dependency graphs with cycle detection, symbol resolution, and depth >= 3 traversal."""

    def __init__(self) -> None:
        self.nodes: Dict[str, MultiHopDependencyNode] = {}
        self.edges: List[SemanticDependencyEdge] = []
        self._file_to_nodes: Dict[str, List[MultiHopDependencyNode]] = {}
        self._edge_signatures: Set[Tuple[str, str, str, str]] = set()

    def add_node(self, node: MultiHopDependencyNode) -> None:
        """Adds a symbol or file node to the graph and indexes by chunk_id and canonical file_path."""
        self.nodes[node.chunk_id] = node
        file_key = _normalize_dependency_path(node.file_path)
        self._file_to_nodes.setdefault(file_key, []).append(node)

    def add_edge(self, edge: SemanticDependencyEdge) -> None:
        """Adds a dependency edge, preventing duplicates and attaching to symbol nodes."""
        src_file = _normalize_dependency_path(edge.source_file)
        tgt_file = _normalize_dependency_path(edge.target_file)
        caller_sym = getattr(edge, "caller_symbol", None) or getattr(edge, "caller_name", None) or ""
        edge_sig = (src_file, tgt_file, caller_sym, edge.callee_name or "")

        if edge_sig in self._edge_signatures:
            return  # Prevent duplicate edge registration
        self._edge_signatures.add(edge_sig)
        self.edges.append(edge)

        # Attach edge to direct chunk node if source_file matches chunk_id
        if edge.source_file in self.nodes:
            if edge not in self.nodes[edge.source_file].outgoing_edges:
                self.nodes[edge.source_file].outgoing_edges.append(edge)

        # Attach to all granular symbol nodes belonging to source_file
        for sym_node in self._file_to_nodes.get(src_file, []):
            if edge not in sym_node.outgoing_edges:
                sym_node.outgoing_edges.append(edge)

    def traverse_dependency_closure(
        self,
        root_chunk_ids: List[str],
        max_depth: int = 3,
    ) -> Dict[str, Any]:
        """Traverses transitive dependencies up to max_depth with cycle detection and symbol resolution.
        
        Returns:
            Dict containing:
            - retained_chunk_ids: Set of reachable chunk IDs
            - visited_edges: List of traversed SemanticDependencyEdges
            - cycles_detected: List of circular edge descriptors
            - coverage_by_depth: Dict[int, int] counting chunks discovered at depth 1, 2, 3
        """
        visited_nodes: Set[str] = set()
        visited_edges: List[SemanticDependencyEdge] = []
        cycles_detected: List[str] = []
        coverage_by_depth: Dict[int, int] = {d: 0 for d in range(1, max_depth + 1)}

        # Deterministic queue initialization: sort root IDs
        queue: List[Tuple[str, int, List[str]]] = []
        for r_id in sorted(root_chunk_ids):
            r_file = _normalize_dependency_path(r_id)
            if r_id in self.nodes:
                visited_nodes.add(r_id)
                queue.append((r_id, 1, [r_id]))
            elif r_file in self._file_to_nodes:
                for sym_n in self._file_to_nodes[r_file]:
                    if sym_n.chunk_id not in visited_nodes:
                        visited_nodes.add(sym_n.chunk_id)
                        queue.append((sym_n.chunk_id, 1, [sym_n.chunk_id]))

        while queue:
            curr_id, depth, chain = queue.pop(0)
            if depth > max_depth:
                continue

            node = self.nodes.get(curr_id)
            if not node:
                continue

            # Deterministic edge iteration: sort outgoing edges
            sorted_edges = sorted(
                node.outgoing_edges,
                key=lambda e: (e.source_file or "", e.target_file or "", e.callee_name or ""),
            )

            for edge in sorted_edges:
                target_file = _normalize_dependency_path(edge.target_file)
                target_sym = edge.callee_name

                # Target chunk IDs resolution: direct node, or symbol nodes in target_file
                resolved_targets: List[str] = []
                target_key = edge.target_file or edge.callee_name
                if target_key in self.nodes:
                    resolved_targets.append(target_key)
                elif target_file in self._file_to_nodes:
                    for sym_n in self._file_to_nodes[target_file]:
                        if not target_sym or target_sym in sym_n.chunk_id:
                            resolved_targets.append(sym_n.chunk_id)
                    if not resolved_targets:
                        resolved_targets = [sym_n.chunk_id for sym_n in self._file_to_nodes[target_file]]

                edge.hop_depth = depth
                edge.provenance_chain = list(chain)

                # If no targets could be resolved (missing dependency target), record edge safely without crash
                if not resolved_targets:
                    if edge not in visited_edges:
                        visited_edges.append(edge)
                    continue

                for t_id in resolved_targets:
                    if t_id in chain or target_file in [c.split("::")[0] for c in chain]:
                        edge.is_cycle = True
                        cycle_desc = f"{curr_id} -> {t_id} (cycle in {' -> '.join(chain)})"
                        if cycle_desc not in cycles_detected:
                            cycles_detected.append(cycle_desc)
                        if edge not in visited_edges:
                            visited_edges.append(edge)
                        continue

                    if edge not in visited_edges:
                        visited_edges.append(edge)

                    if t_id not in visited_nodes and t_id in self.nodes:
                        visited_nodes.add(t_id)
                        coverage_by_depth[depth] = coverage_by_depth.get(depth, 0) + 1
                        queue.append((t_id, depth + 1, chain + [t_id]))

        return {
            "retained_chunk_ids": visited_nodes,
            "visited_edges": visited_edges,
            "cycles_detected": cycles_detected,
            "coverage_by_depth": coverage_by_depth,
        }


class SemanticSymbolResolver:
    """Resolves imported aliases, CommonJS exports, and chained calls across modules."""

    @staticmethod
    def resolve_alias_or_import(
        callee_receiver: Optional[str],
        callee_name: str,
        import_table: Dict[str, str],  # Maps local alias -> target module
        symbol_table: Dict[str, str],  # Maps symbol -> defining file
    ) -> Tuple[DependencyTier, Optional[str], float]:
        """Resolves an invocation into a Tier 1, Tier 2, or Tier 3 relationship.
        
        Returns:
            (tier, resolved_target_file, resolution_confidence)
        """
        # 1. Direct local or imported symbol match
        if callee_name in symbol_table:
            return DependencyTier.TIER1_RESOLVED, symbol_table[callee_name], 1.0

        # 2. Member invocation with resolved receiver: e.g. client.fetchData() where client -> './client'
        if callee_receiver and callee_receiver in import_table:
            target_mod = import_table[callee_receiver]
            return DependencyTier.TIER1_RESOLVED, target_mod, 0.95

        # 3. Dynamic call: eval, Function, computed property
        if callee_name in ("<dynamic_call>", "<computed_call>", "eval", "Function") or (callee_receiver and callee_receiver.startswith("(") and "as any" in callee_receiver):
            return DependencyTier.TIER3_UNRESOLVED, None, 0.20

        # 4. Inferred member call: e.g. this.svc.validate() or utils.merge()
        if callee_receiver:
            return DependencyTier.TIER2_INFERRED, f"{callee_receiver}.{callee_name}", 0.75

        # 5. Unresolved bare call
        return DependencyTier.TIER2_INFERRED, callee_name, 0.60


class EvidencePurityCalculator:
    """Calculates token-weighted evidence precision (evidence purity) and retention overhead."""

    @staticmethod
    def calculate_purity(
        gold_tokens: int,
        total_retained_tokens: int,
        protected_non_gold_tokens: int = 0,
    ) -> Dict[str, float]:
        """Calculates evidence purity, protective headroom, and noise overhead."""
        if total_retained_tokens <= 0:
            return {
                "evidence_purity_pct": 0.0,
                "protective_headroom_pct": 0.0,
                "noise_overhead_pct": 0.0,
                "retention_overhead_pct": 0.0,
            }

        purity = (gold_tokens / total_retained_tokens) * 100.0
        prot_overhead = (protected_non_gold_tokens / total_retained_tokens) * 100.0
        ret_overhead = ((total_retained_tokens - gold_tokens) / total_retained_tokens) * 100.0
        noise = max(0.0, ret_overhead - prot_overhead)

        return {
            "evidence_purity_pct": round(purity, 2),
            "protective_headroom_pct": round(prot_overhead, 2),
            "noise_overhead_pct": round(noise, 2),
            "retention_overhead_pct": round(ret_overhead, 2),
        }


# =====================================================================
# 5. HARD TIER 3 CONSTRAINED KNAPSACK SOLVER & RECOVERY DISPATCHER
# =====================================================================

def solve_tier3_constrained_knapsack(
    candidates: List[ScoredChunk],
    net_budget: int,
    solver_mode: str = "exact",
    allow_recovery: bool = True,
    allow_dynamic_escalation: bool = False,
    scoring_engine: Optional[TokenScoringEngine] = None,
) -> Tuple[List[ScoredChunk], List[ScoredChunk], Optional[RecoveryResult]]:
    """Enforces Tier 3 protected evidence as a hard mathematical constraint.

    Guarantees:
    1. Extracts all Tier 3 / protected evidence before knapsack execution.
    2. Enforces non-negotiable retention of 100% of Tier 3 evidence.
    3. Deducts protected tokens from net budget before solving knapsack on Tier 1 & Tier 2.
    4. If protected tokens exceed net budget:
       - If allow_recovery is True: executes recovery ladder (splitting, escalation).
       - If recovery cannot resolve or allow_recovery is False: raises BudgetConflictException.
    5. Never silently drops Tier 3 protected evidence.
    """
    tier3_protected: List[ScoredChunk] = []
    regular_candidates: List[ScoredChunk] = []

    for c in candidates:
        is_t3 = (
            getattr(c, "is_protected", False) or
            getattr(c, "is_uncertain_dependency", False) or
            getattr(c, "tier", None) == DependencyTier.TIER3_UNRESOLVED
        )
        if is_t3:
            c.is_protected = True
            tier3_protected.append(c)
        else:
            regular_candidates.append(c)

    protected_tokens = sum(c.tokens for c in tier3_protected)

    # 1. Zero or Negative Budget Check
    if net_budget <= 0:
        if protected_tokens > 0:
            raise BudgetConflictException(
                f"HARD CONSTRAINT VIOLATION: Context budget is {net_budget} while "
                f"{len(tier3_protected)} Tier 3 protected chunks ({protected_tokens} tokens) exist. "
                f"Refusing silent evidence omission!"
            )
        return [], regular_candidates, None

    # 2. Protected Evidence Overflow Check
    if protected_tokens > net_budget:
        if not allow_recovery:
            raise BudgetConflictException(
                f"HARD CONSTRAINT VIOLATION: Protected Tier 3 evidence ({protected_tokens} tokens) "
                f"exceeds net budget ({net_budget} tokens). Refusing silent evidence omission!"
            )
        recovery_result = execute_protected_recovery_sequence(
            protected_chunks=tier3_protected,
            regular_candidates=regular_candidates,
            net_budget=net_budget,
            allow_dynamic_escalation=allow_dynamic_escalation,
        )
        return tier3_protected, regular_candidates, recovery_result

    # 3. Deduct protected tokens from available budget
    remaining_budget = net_budget - protected_tokens

    # 4. Score remaining regular candidates (Tier 1 & Tier 2)
    engine = scoring_engine or TokenScoringEngine()
    engine.score_chunks(regular_candidates, selected_seeds=tier3_protected)

    # 5. Exact 0-1 Knapsack DP on remaining candidates
    if solver_mode == "exact":
        selected_reg, dropped_reg, _ = solve_exact_01_knapsack(regular_candidates, remaining_budget)
    else:
        selected_reg, dropped_reg, _ = solve_greedy_density_knapsack(
            regular_candidates, remaining_budget, engine, protected_seeds=tier3_protected, recalculate_scores=True
        )

    # Retain all Tier 3 protected + knapsack-selected regular items
    return tier3_protected + selected_reg, dropped_reg, None

