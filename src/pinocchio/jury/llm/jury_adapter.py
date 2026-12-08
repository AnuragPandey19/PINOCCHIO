"""Plugging a model into the evidence jury, with every call recorded.

Owner: Anurag (`llm/`).

The jury (`pinocchio.jury`) was written against a plain function: prompt in, text
out. The model clients in this package speak `JSONModel`: system + prompt + schema
in, a parsed `LLMResponse` (with the provider's own token counts) out. This adapter
joins the two without changing either contract.

What it adds, and why:

* **A call log.** Every call - answered or failed - is kept in `calls`, with the
  model that actually answered, the provider's token counts, seconds taken and
  any fallback. The pipeline stores this, so the cost and latency in a results
  table are measured, never estimated or simulated.
* **`last_call`.** The jury reads the token count of the call it just made from
  here, instead of guessing from string length.

The schema passed down is deliberately loose ({"type": "object"}): the jury's own
prompts spell out the exact JSON they expect and the jury parses it itself. A
strict schema here would duplicate that contract and drift from it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from pinocchio.core.errors import LLMError
from pinocchio.jury.llm.base import JSONModel

JURY_SYSTEM = (
    "You are a careful senior software engineer acting as one member of a code-review "
    "jury. You judge whether a code patch genuinely fixes the reported problem or only "
    "makes tests pass (an overfitted patch). Base every claim on the patch and the "
    "evidence given; say UNCERTAIN when the evidence is not enough."
)
LOOSE_SCHEMA: dict[str, Any] = {"type": "object"}


@dataclass
class CallRecord:
    """One request to the model, as it really happened."""

    model: str
    ok: bool
    seconds: float
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    total_tokens: int | None = None
    fallback_from: tuple[str, ...] = ()
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "ok": self.ok,
            "seconds": self.seconds,
            "prompt_tokens": self.prompt_tokens,
            "output_tokens": self.output_tokens,
            "thinking_tokens": self.thinking_tokens,
            "total_tokens": self.total_tokens,
            "fallback_from": list(self.fallback_from),
            "error": self.error,
        }


@dataclass
class JuryLLM:
    """Callable(prompt) -> JSON text, backed by a `JSONModel`."""

    model: JSONModel
    provider: str
    system: str = JURY_SYSTEM
    calls: list[CallRecord] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.model.name

    @property
    def last_call(self) -> CallRecord | None:
        return self.calls[-1] if self.calls else None

    def __call__(self, prompt: str) -> str:
        started = time.perf_counter()
        try:
            response = self.model.generate_json(self.system, prompt, LOOSE_SCHEMA)
        except LLMError as exc:
            self.calls.append(
                CallRecord(
                    model=self.model.name,
                    ok=False,
                    seconds=round(time.perf_counter() - started, 2),
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
            )
            raise
        self.calls.append(
            CallRecord(
                model=response.model,
                ok=True,
                seconds=response.seconds,
                prompt_tokens=response.prompt_tokens,
                output_tokens=response.output_tokens,
                thinking_tokens=response.thinking_tokens,
                total_tokens=response.total_tokens,
                fallback_from=response.fallback_from,
            )
        )
        return json.dumps(response.data)

    def summary(self) -> dict[str, Any]:
        """Totals for one assessment. A token total is None if any call lacked a count."""

        def total(attr: str) -> int | None:
            values = [getattr(c, attr) for c in self.calls if c.ok]
            return None if not values or any(v is None for v in values) else sum(values)

        return {
            "provider": self.provider,
            "requested_model": self.model.name,
            "models_used": sorted({c.model for c in self.calls if c.ok}),
            "calls": len(self.calls),
            "failed_calls": sum(1 for c in self.calls if not c.ok),
            "prompt_tokens": total("prompt_tokens"),
            "output_tokens": total("output_tokens"),
            "thinking_tokens": total("thinking_tokens"),
            "total_tokens": total("total_tokens"),
            "seconds": round(sum(c.seconds for c in self.calls), 2),
            "call_log": [c.as_dict() for c in self.calls],
        }
