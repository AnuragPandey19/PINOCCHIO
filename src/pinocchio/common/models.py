"""Core data models — the vocabulary every other module speaks.

Owner: Anurag (`common/`).

Why this module exists: four people build eight modules against these types. If
two of them invent their own `Instance`, the project spends a week reconciling
them. `Architecture.md` §4 fixes the shapes; this file is their single definition.

`Rules.md` R5.7 — this module imports nothing from the project except `errors`.
Nothing here reaches for configuration, a ledger, or a tokenizer.

Deviations from `Architecture.md` §4, both deliberate and recorded:

* `Chunk.tokenizer` — added per `Memory.md` D3. `token_count` is meaningless
  without knowing which tokenizer produced it, and the whole project is a cost
  measurement. When the model is chosen in Phase 4 and the tokenizer changes,
  this field is what makes stale counts visible instead of silently incomparable.
* `Verdict.layer_resolved` is a `Literal`, not a free `str`, so mypy rejects a
  typo that would otherwise only surface as a missing row in a results table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pinocchio.common.errors import InstanceMalformed

# Where a verdict came from. `budget_exhausted` is not a failure: it is a verdict
# returned under a spent budget, which is a first-class outcome of this project
# (`Architecture.md` §6.4) and must be countable in results.
LayerResolved = Literal["filter", "agent", "escalation", "budget_exhausted", "baseline", "error"]

# What kind of source construct a chunk came from.
ChunkKind = Literal["function", "class", "module"]


@dataclass(frozen=True)
class Instance:
    """One patch to verify, with its ground truth.

    Frozen because an instance is evidence. A verifier that could mutate the
    instance it is being judged on would make every result unreproducible.

    `label` is `None` for unlabelled data. `gold_files` and `gold_functions` are
    the retrieval ground truth (`PRD.md` G5) — what the *real* fix touched, which
    is not necessarily what the proposed patch touches.
    """

    instance_id: str
    repo_url: str
    base_commit: str
    """Repository state BEFORE the fix. Indexing at the post-fix commit would leak
    the answer into retrieval and quietly inflate every accuracy number."""
    issue_text: str
    patch_diff: str
    label: bool | None
    """True = correct, False = overfitted/incorrect, None = unlabelled."""
    gold_files: list[str]
    gold_functions: list[str]
    """Retrieval ground truth, formatted "path/to/file.py::function_name"."""
    source: str
    """Provenance: ci-repair-bench | swebench | defects4j | fixture."""
    metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Reject an instance that cannot honestly become a data point.

        Validated here rather than at the point of use because `Rules.md` R4.1
        says to fail loudly at the boundary: a malformed instance discovered
        mid-evaluation costs a run, one discovered at load costs a second.
        """
        if not self.instance_id:
            raise InstanceMalformed("<empty>", "instance_id is empty")
        if not self.base_commit:
            raise InstanceMalformed(self.instance_id, "base_commit is empty")
        if not self.patch_diff.strip():
            raise InstanceMalformed(self.instance_id, "patch_diff is empty")
        if not self.source:
            raise InstanceMalformed(self.instance_id, "source is empty — provenance is required")


@dataclass(frozen=True)
class Chunk:
    """One indexed unit of code, with its exact cost to read.

    `token_count` is measured, never estimated (`Rules.md` R3.1), and is only
    comparable to another count produced by the same `tokenizer`.
    """

    chunk_id: str
    """Stable identity, formatted "path/to/file.py::ClassName::method"."""
    file_path: str
    start_line: int
    end_line: int
    kind: ChunkKind
    content: str
    token_count: int
    tokenizer: str
    """Name of the tokenizer that produced `token_count` (Memory.md D3)."""


@dataclass(frozen=True)
class EvidenceStep:
    """One step of an agent's reasoning: what it bought, and what it cost.

    Frozen: the evidence trail is the audit record behind a reported number. If a
    step could be edited after the fact, `Rules.md` R0.3 would be unenforceable.
    """

    step: int
    tool: str
    args: dict[str, object]
    result_summary: str
    tokens_charged: int
    budget_remaining: int


@dataclass
class Verdict:
    """The output contract from `PRD.md` §7 — identical across CLI, bot and demo.

    Not frozen: the pipeline builds a verdict across up to three layers, and each
    layer legitimately updates it. It is frozen in practice by being written to a
    run record the moment it is complete.

    `error` being set does not mean no verdict: `Rules.md` R4.3 requires that an
    unverifiable instance still returns a `Verdict`, with `layer_resolved="error"`
    and the reason recorded, so it lands in the denominator rather than vanishing.
    """

    verdict: bool
    """True = the patch is judged correct."""
    confidence: float
    budget_allocated: int
    tokens_spent: int
    escalated: bool
    layer_resolved: LayerResolved
    evidence: list[EvidenceStep]
    reasoning: str
    retrieved_locations: list[str]
    """What the method actually read, formatted like `Instance.gold_functions`, so
    the two are directly comparable for the retrieval metric."""
    run_id: str
    config_hash: str
    error: str | None = None

    @property
    def overspent(self) -> bool:
        """True if this verdict cost more than it was allocated.

        Exists so that overspending is *detectable in the data* and not only by
        trusting the ledger. A verdict where this is True is a bug of the highest
        severity (`Rules.md` R0.2) and the harness should refuse to report it.
        """
        return self.tokens_spent > self.budget_allocated
