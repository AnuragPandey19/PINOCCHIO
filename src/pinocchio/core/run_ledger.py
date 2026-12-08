"""Run Ledger V2 — Immutable execution facts, provenance, and cost tracking.

Captures the complete audit trail of a PINOCCHIO verification run:
- Immutable run ID
- Repository / commit / PR provenance
- Patch identity (SHA-256, line metrics)
- Model execution facts (requested vs. actual model, latency, retries, fallback)
- Token accounting (prompt, completion, budget, pruned context)
- Evidence provenance (retrieval chunks, pruning stats, heuristic overfitting score)
- Verified vs. Unknown USD cost accounting

CRITICAL INVARIANT:
Do NOT invent USD costs when provider/model pricing cannot be verified.
Only official, verified provider rate-cards may yield `CostStatus.VERIFIED`.
Unlisted models, free-tier routers, and unknown models strictly resolve to
`CostStatus.UNKNOWN` with `usd_cost = None`.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pinocchio_research.context.bundle import ContextBundle


class CostStatus(StrEnum):
    """Status of USD cost computation for the run."""

    VERIFIED = "VERIFIED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class VerifiedRateCard:
    """Official commercial provider rate-card with citation URL and effective date."""

    provider: str
    model: str
    input_price_per_1k: float
    output_price_per_1k: float
    currency: str = "USD"
    pricing_source_url: str = ""
    effective_date: str = ""


# Verified rate-cards for official commercial APIs (rates in USD per 1,000 tokens).
# Format: VerifiedRateCard with explicit pricing URL and verified effective date.
OFFICIAL_RATE_CARDS: dict[str, dict[str, VerifiedRateCard]] = {
    "openai": {
        "gpt-4o-mini": VerifiedRateCard(
            provider="OpenAI",
            model="gpt-4o-mini",
            input_price_per_1k=0.00015,
            output_price_per_1k=0.0006,
            currency="USD",
            pricing_source_url="https://openai.com/api/pricing/",
            effective_date="2024-07-18",
        ),
        "gpt-4o": VerifiedRateCard(
            provider="OpenAI",
            model="gpt-4o",
            input_price_per_1k=0.0025,
            output_price_per_1k=0.010,
            currency="USD",
            pricing_source_url="https://openai.com/api/pricing/",
            effective_date="2024-05-13",
        ),
    },
    "anthropic": {
        "claude-3-5-sonnet": VerifiedRateCard(
            provider="Anthropic",
            model="claude-3-5-sonnet",
            input_price_per_1k=0.003,
            output_price_per_1k=0.015,
            currency="USD",
            pricing_source_url="https://www.anthropic.com/pricing",
            effective_date="2024-06-20",
        ),
        "claude-3-haiku": VerifiedRateCard(
            provider="Anthropic",
            model="claude-3-haiku",
            input_price_per_1k=0.00025,
            output_price_per_1k=0.00125,
            currency="USD",
            pricing_source_url="https://www.anthropic.com/pricing",
            effective_date="2024-03-07",
        ),
    },
}


@dataclass
class RepoProvenance:
    """Provenance of the ingested source repository and pull request."""

    repo: str | None = None
    pr_number: int | None = None
    input_mode: str = "unknown"
    title: str = ""
    base_commit: str | None = None
    head_commit: str | None = None


@dataclass
class PatchIdentity:
    """Structural identity and dimensions of the analyzed patch."""

    patch_hash: str
    size_bytes: int = 0
    changed_files_count: int = 0
    added_lines_count: int = 0
    removed_lines_count: int = 0


@dataclass
class ModelExecutionFacts:
    """Facts regarding LLM provider, requested model, actual model, and latency."""

    provider: str = "None"
    requested_model: str = "None"
    actual_model: str = "unknown"
    prompt_version: str = "v1.3"
    calls_made: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    fallback_used: bool = False
    retries_attempted: int = 0
    last_error: str | None = None
    latency_ms: float = 0.0


@dataclass
class TokenAccounting:
    """Exact token counts across prompt, completion, and pruning phases."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    context_budget: int = 0
    pruned_context_tokens: int = 0


@dataclass
class EvidenceProvenance:
    """Retrieval, pruning, and heuristic overfitting evidence trace."""

    retrieved_chunks_count: int = 0
    pruned_chunks_count: int = 0
    protected_chunks_count: int = 0
    candidate_chunk_ids: list[str] = field(default_factory=list)
    selected_chunk_ids: list[str] = field(default_factory=list)
    overfitting_score: float = 0.0
    overfitting_signals_count: int = 0
    overfitting_groups_count: int = 0


@dataclass
class CostAccounting:
    """USD cost determination with verified rate-card backing."""

    cost_status: CostStatus = CostStatus.UNKNOWN
    usd_cost: float | None = None
    rate_card_source: str | None = None
    price_per_1k_input: float | None = None
    price_per_1k_output: float | None = None
    currency: str = "USD"
    pricing_source_url: str | None = None
    effective_date: str | None = None


def compute_verified_cost(
    provider: str,
    actual_model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> CostAccounting:
    """Compute USD cost strictly against official verified rate-cards.

    Never invents or guesses pricing for unknown models or routers.
    """
    prov_key = provider.strip().lower()
    mod_key = actual_model.strip().lower()

    # Search verified provider table
    provider_cards = OFFICIAL_RATE_CARDS.get(prov_key)
    card: VerifiedRateCard | None = None

    if provider_cards:
        for model_name, rate_card in provider_cards.items():
            if model_name in mod_key:
                card = rate_card
                break

    if card is None:
        # Unverified provider or model (e.g., OpenRouter free tier, unknown, local)
        return CostAccounting(
            cost_status=CostStatus.UNKNOWN,
            usd_cost=None,
            rate_card_source=None,
            price_per_1k_input=None,
            price_per_1k_output=None,
            currency="USD",
            pricing_source_url=None,
            effective_date=None,
        )

    cost = (prompt_tokens / 1000.0) * card.input_price_per_1k + (
        completion_tokens / 1000.0
    ) * card.output_price_per_1k
    return CostAccounting(
        cost_status=CostStatus.VERIFIED,
        usd_cost=round(cost, 6),
        rate_card_source=f"official_rate_card:{prov_key}",
        price_per_1k_input=card.input_price_per_1k,
        price_per_1k_output=card.output_price_per_1k,
        currency=card.currency,
        pricing_source_url=card.pricing_source_url,
        effective_date=card.effective_date,
    )


@dataclass(frozen=True)
class RunLedgerV2:
    """Immutable Run Ledger V2 recording execution facts, provenance, and cost status."""

    run_id: str
    timestamp_utc: str
    provenance: RepoProvenance
    patch: PatchIdentity
    model: ModelExecutionFacts
    tokens: TokenAccounting
    evidence: EvidenceProvenance
    cost: CostAccounting
    schema_version: str = "2.0"

    def __post_init__(self) -> None:
        if not self.run_id or not self.run_id.strip():
            raise ValueError("run_id must be a non-empty string")

    def to_dict(self) -> dict[str, Any]:
        """Convert ledger to a JSON-serializable dictionary."""
        d = asdict(self)
        d["cost"]["cost_status"] = self.cost.cost_status.value
        return d

    def to_json(self, indent: int = 2) -> str:
        """Serialize ledger to formatted JSON."""
        return json.dumps(self.to_dict(), indent=indent)

    def save(self, path: Path | str) -> Path:
        """Persist the ledger record to a JSON file."""
        target_path = Path(path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(self.to_json(), encoding="utf-8")
        return target_path

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunLedgerV2:
        """Reconstruct a RunLedgerV2 instance from a serialized dictionary."""
        cost_dict = dict(data["cost"])
        cost_status = CostStatus(cost_dict.pop("cost_status"))
        cost = CostAccounting(cost_status=cost_status, **cost_dict)

        return cls(
            run_id=data["run_id"],
            timestamp_utc=data["timestamp_utc"],
            provenance=RepoProvenance(**data["provenance"]),
            patch=PatchIdentity(**data["patch"]),
            model=ModelExecutionFacts(**data["model"]),
            tokens=TokenAccounting(**data["tokens"]),
            evidence=EvidenceProvenance(**data["evidence"]),
            cost=cost,
            schema_version=data.get("schema_version", "2.0"),
        )

    @classmethod
    def from_json(cls, json_str: str) -> RunLedgerV2:
        """Reconstruct a RunLedgerV2 instance from a JSON string."""
        return cls.from_dict(json.loads(json_str))

    @classmethod
    def from_context_bundle(
        cls,
        bundle: ContextBundle,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> RunLedgerV2:
        """Construct a RunLedgerV2 instance directly from Steps 1–3 ContextBundle."""
        runtime = bundle.runtime_status
        provider = runtime.provider if runtime else "None"
        req_model = runtime.requested_model if runtime else "None"
        act_model = runtime.actual_model if runtime else "unknown"
        calls_made = runtime.calls_made if runtime else 0
        succ_calls = runtime.successful_calls if runtime else 0
        fail_calls = runtime.failed_calls if runtime else 0
        fallback = runtime.fallback_used if runtime else False
        last_err = runtime.last_error if runtime else None
        latency = runtime.latency_ms if runtime else 0.0

        # Calculate patch dimensions
        diff_text = bundle.ingested_pr.unified_diff or ""
        added = sum(
            1
            for line in diff_text.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        )
        removed = sum(
            1
            for line in diff_text.splitlines()
            if line.startswith("-") and not line.startswith("---")
        )

        meta = bundle.ingested_pr.metadata
        repo_str = (
            f"{meta.repo_owner}/{meta.repo_name}"
            if meta.repo_owner and meta.repo_name
            else (meta.repo_name or None)
        )
        provenance = RepoProvenance(
            repo=repo_str,
            pr_number=meta.pr_number,
            input_mode=meta.input_mode,
            title=meta.title,
            base_commit=meta.base_sha or None,
            head_commit=meta.head_sha or None,
        )

        patch = PatchIdentity(
            patch_hash=bundle.patch_hash,
            size_bytes=len(diff_text.encode("utf-8")),
            changed_files_count=len(bundle.ingested_pr.changed_files),
            added_lines_count=added,
            removed_lines_count=removed,
        )

        model = ModelExecutionFacts(
            provider=provider,
            requested_model=req_model,
            actual_model=act_model,
            calls_made=calls_made,
            successful_calls=succ_calls,
            failed_calls=fail_calls,
            fallback_used=fallback,
            last_error=last_err,
            latency_ms=latency,
        )

        # Estimate/measure tokens
        pruned_toks = bundle.pruning_report.tokens_after if bundle.pruning_report else 0
        total_toks = prompt_tokens + completion_tokens

        tokens = TokenAccounting(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_toks,
            context_budget=bundle.token_budget,
            pruned_context_tokens=pruned_toks,
        )

        overfitting = bundle.overfitting_report
        ovf_score = overfitting.overfitting_score if overfitting else 0.0
        ovf_signals = len(overfitting.signals) if overfitting else 0
        ovf_groups = len(overfitting.grouped_signals) if overfitting else 0

        selected_ids = (
            [c.chunk.chunk_id for c in bundle.selected_chunks] if bundle.selected_chunks else []
        )
        candidate_ids = list(selected_ids)

        pruned_count = 0
        protected_count = 0
        if bundle.pruning_report:
            pruned_count = getattr(
                bundle.pruning_report,
                "pruned_chunks_count",
                bundle.pruning_report.chunks_before - bundle.pruning_report.chunks_after,
            )
            protected_count = getattr(
                bundle.pruning_report,
                "protected_chunks_kept",
                getattr(bundle.pruning_report, "protected_chunks_retained", 0),
            )

        evidence = EvidenceProvenance(
            retrieved_chunks_count=len(bundle.selected_chunks),
            pruned_chunks_count=pruned_count,
            protected_chunks_count=protected_count,
            candidate_chunk_ids=candidate_ids,
            selected_chunk_ids=selected_ids,
            overfitting_score=ovf_score,
            overfitting_signals_count=ovf_signals,
            overfitting_groups_count=ovf_groups,
        )

        cost = compute_verified_cost(
            provider=provider,
            actual_model=act_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

        return cls(
            run_id=bundle.run_id,
            timestamp_utc=bundle.generated_at or datetime.now(UTC).isoformat(),
            provenance=provenance,
            patch=patch,
            model=model,
            tokens=tokens,
            evidence=evidence,
            cost=cost,
        )
