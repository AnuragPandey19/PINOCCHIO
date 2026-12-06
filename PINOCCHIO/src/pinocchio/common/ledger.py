"""`BudgetLedger` — the single source of truth for token cost.

Owner: Anurag (`common/`).

Why this module exists, stated plainly: **this project measures token cost, and
this class is the only thing that measures it.** Every token of context that
reaches a model — retrieved chunks, tool results, file contents, outlines, prompt
templates — passes through `charge()` first (`Rules.md` R0.2). A component that
adds context without charging makes every number the project reports wrong, and
nothing downstream can detect that it happened.

Three design decisions worth knowing before you change anything here:

1. **A failed charge does not mutate.** If `charge()` raises, the ledger is exactly
   as it was. Half-spending on the way to an exception would make `spent`
   disagree with `history()`, and the evidence trail would stop being an audit.

2. **The ledger is not owned by the agent** (`Architecture.md` §9). It is
   constructed outside and passed in, so the agent cannot mark its own homework,
   and so baselines are charged by the identical mechanism — otherwise the cost
   comparison at the centre of the project would not be like-for-like.

3. **Contract violations raise `ValueError`, budget exhaustion raises
   `BudgetExceeded`.** Charging a negative number of tokens is a bug in the
   caller, not a runtime condition worth handling; giving it a domain name would
   invite someone to catch it.

Not thread-safe, deliberately. Concurrency in this project is at the instance
level (`Architecture.md` §11) and each instance gets its own ledger, so locking
would add cost and a failure mode for no gain.
"""

from __future__ import annotations

from pinocchio.common.errors import BudgetExceeded


class BudgetLedger:
    """Tracks token spend against a fixed allocation, and refuses to exceed it."""

    def __init__(self, budget: int) -> None:
        """Create a ledger with `budget` tokens available.

        A budget of zero is legitimate and meaningful: it is the leftmost point of
        the headline curve (`PRD.md` F9), the case where a verifier is allowed no
        context at all. It must behave correctly, not be treated as unset.
        """
        if budget < 0:
            raise ValueError(f"budget must be >= 0, got {budget}")
        self._budget = budget
        self._spent = 0
        self._history: list[tuple[int, str]] = []

    @property
    def budget(self) -> int:
        """The original allocation. Never changes for the life of the ledger."""
        return self._budget

    @property
    def spent(self) -> int:
        """Tokens charged so far. Never exceeds `budget`."""
        return self._spent

    @property
    def remaining(self) -> int:
        """Tokens still available. Never negative."""
        return self._budget - self._spent

    def can_afford(self, tokens: int) -> bool:
        """Whether `tokens` could be charged right now without exceeding the budget.

        Exists so the agent can be told a price *before* buying
        (`Architecture.md` §5.3). That is the difference between budget-*aware*
        planning and merely budget-limited execution, which is the project's
        contribution.
        """
        if tokens < 0:
            raise ValueError(f"tokens must be >= 0, got {tokens}")
        return tokens <= self.remaining

    def charge(self, tokens: int, reason: str) -> None:
        """Charge `tokens` against the budget, attributed to `reason`.

        Raises `BudgetExceeded` if the charge does not fit, leaving the ledger
        untouched. Callers that want to avoid the exception check `can_afford`
        first; callers that let it raise get a ledger they can still trust.

        `reason` is required and must be non-empty. An unattributed charge makes
        the cost-by-layer breakdown (`Design.md` §2.3) impossible to produce and
        an evidence trail impossible to audit.
        """
        if tokens < 0:
            raise ValueError(f"tokens must be >= 0, got {tokens}")
        if not reason.strip():
            raise ValueError(
                "reason must be a non-empty string; unattributed charges are not allowed"
            )
        if tokens > self.remaining:
            raise BudgetExceeded(requested=tokens, remaining=self.remaining, reason=reason)
        self._spent += tokens
        self._history.append((tokens, reason))

    def history(self) -> list[tuple[int, str]]:
        """Every successful charge, in order, as `(tokens, reason)`.

        Returns a copy: the history is the audit record behind a reported cost,
        and handing out the live list would let a caller edit it.
        """
        return list(self._history)

    def __repr__(self) -> str:
        return (
            f"BudgetLedger(budget={self._budget}, spent={self._spent}, remaining={self.remaining})"
        )


# Export Phase 2 Run Ledger V2 components
from pinocchio.common.run_ledger import (  # noqa: E402
    CostAccounting,
    CostStatus,
    EvidenceProvenance,
    ModelExecutionFacts,
    PatchIdentity,
    RepoProvenance,
    RunLedgerV2,
    TokenAccounting,
    compute_verified_cost,
)

__all__ = [
    "BudgetLedger",
    "CostAccounting",
    "CostStatus",
    "EvidenceProvenance",
    "ModelExecutionFacts",
    "PatchIdentity",
    "RepoProvenance",
    "RunLedgerV2",
    "TokenAccounting",
    "compute_verified_cost",
]
