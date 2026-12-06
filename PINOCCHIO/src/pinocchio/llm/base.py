"""What every language-model provider shares: the answer type, the interface, fallbacks.

Owner: Anurag (`llm/`).

The checks talk to `JSONModel` only, so a provider can be swapped without touching
them. Two exist for mid-sem:

    gemini.py   Google Gemini (generateContent, schema enforced by Google)
    nvidia.py   NVIDIA's hosted models (OpenAI-style chat API, schema checked by us)

Token counts are normalised to four names so reports can compare providers:

    prompt    tokens sent (the evidence)
    output    tokens of the visible answer
    thinking  tokens the model spent reasoning before answering (0 if it does not)
    total     everything the provider charged for this call

Each provider's own usage report is also kept verbatim in `LLMResponse.usage`.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from pinocchio.common.errors import (
    LLMBadOutput,
    LLMError,
    LLMQuotaError,
    LLMRequestFailed,
    LLMUnavailable,
)

BUSY_STATUSES = frozenset({429, 500, 502, 503, 504})
PATIENCE_SECONDS = 10.0
"""With a fallback model available, waiting longer than this for a busy one is pointless."""
PATIENT_RETRIES = 4
"""Retries for the LAST model in the list, when there is nothing left to fall back to."""


def busy_retry_plan(patient: bool, max_retries: int) -> tuple[int, Callable[[int], float]]:
    """How many times to retry a busy model, and how long to wait before retry n (0-based).

    Real case (5-6 Oct 2026): Gemini and NVIDIA free endpoints both answered 503
    "overloaded". With another model to try, waiting is wasteful: 1 s, 2 s, move on.
    With nothing left, overload spikes often pass within a minute or two, so the last
    model is retried 4 times after 5, 10, 20 and 40 seconds (75 s in total).
    """
    if patient:
        return max(max_retries, PATIENT_RETRIES), lambda n: min(5.0 * 2**n, 60.0)
    return max_retries, lambda n: float(2**n)


@dataclass(frozen=True)
class LLMResponse:
    """One model answer, already parsed, with what it cost."""

    data: dict[str, Any]
    text: str
    model: str
    """The model the provider reports having used (falls back to the one requested)."""
    usage: dict[str, Any]
    """The provider's own usage report, verbatim."""
    seconds: float
    finish_reason: str | None
    fallback_from: tuple[str, ...] = ()
    """Models tried first and skipped, each with the reason, e.g. "gemini-3.8-flash (HTTP 503)"."""
    tokens: dict[str, int] = field(default_factory=dict)
    """Normalised counts: prompt, output, thinking, total (see module docstring)."""

    @property
    def prompt_tokens(self) -> int | None:
        return self.tokens.get("prompt")

    @property
    def output_tokens(self) -> int | None:
        return self.tokens.get("output")

    @property
    def thinking_tokens(self) -> int | None:
        return self.tokens.get("thinking")

    @property
    def total_tokens(self) -> int | None:
        return self.tokens.get("total")


class JSONModel(Protocol):
    """Anything that can answer a prompt with JSON. The checks depend only on this."""

    @property
    def name(self) -> str: ...

    @property
    def thinking(self) -> str: ...

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any]) -> LLMResponse: ...


def resolve_fallbacks(
    primary: str, defaults: tuple[str, ...], env_var: str, *, enabled: bool = True
) -> tuple[str, ...]:
    """Models to try if `primary` is busy: the env var ("a,b") if set, else `defaults`."""
    if not enabled:
        return ()
    configured = os.environ.get(env_var, "").strip()
    names = [n.strip() for n in configured.split(",")] if configured else list(defaults)
    return tuple(n for n in dict.fromkeys(names) if n and n != primary)


def with_fallbacks(
    models: tuple[str, ...],
    call: Callable[[str, bool], LLMResponse],
    provider: str,
    *,
    patience: bool = True,
) -> LLMResponse:
    """Try the models in order; skip busy and dead ones; then wait for a busy one.

    `call(model, patient)` makes one request; `patient` allows long waits.

    Pass 1 — quick, one model after another:
      * busy or out of quota (429, 5xx) -> remember it, try the next model;
      * retired (410, or "end of life" in the message) or a FALLBACK the key cannot
        use (404) -> skip it for good;
      * anything else (e.g. 400, a request WE got wrong) -> stop and report, naming
        the models tried before it.
    Pass 2 — if nothing answered and some model was only BUSY, wait for the first
    busy one (5, 10, 20, 40 s). Real case (6 Oct 2026): Nemotron was busy, the two
    fallbacks were retired/missing, and the old code gave up without ever waiting
    for the one model that was actually alive.

    With a single model, pass 1 is already patient. `patience=False` skips pass 2,
    for when another provider can be tried instead (see ChainModel).
    """
    history: list[str] = []
    busy: list[str] = []
    single = len(models) == 1
    for index, model in enumerate(models):
        try:
            response = call(model, single and patience)
        except (LLMQuotaError, LLMRequestFailed) as exc:
            status = 429 if isinstance(exc, LLMQuotaError) else exc.status
            if single:
                raise  # one model, already waited for: its own error says it best
            if status in BUSY_STATUSES:
                busy.append(model)
                history.append(f"{model} (busy, HTTP {status})")
                continue
            retired = status == 410 or "end of life" in str(exc).lower()
            if retired or (status == 404 and index > 0):
                history.append(f"{model} ({'retired' if retired else 'not hosted, HTTP 404'})")
                continue
            if history:
                raise LLMRequestFailed(
                    status, f"{model}: {_problem(exc)} (tried before it: {', '.join(history)})"
                ) from exc
            raise
        return dataclasses.replace(response, fallback_from=tuple(history))

    if busy and patience and not single:
        model = busy[0]
        try:
            response = call(model, True)
        except (LLMQuotaError, LLMRequestFailed) as exc:
            status = 429 if isinstance(exc, LLMQuotaError) else exc.status
            history.append(f"{model} again after waiting (HTTP {status})")
            if status not in BUSY_STATUSES:
                raise LLMRequestFailed(
                    status, f"{model}: {_problem(exc)} (tried before it: {', '.join(history)})"
                ) from exc
        else:
            history.append(f"waited for {model}")
            return dataclasses.replace(response, fallback_from=tuple(history))

    tried = ", ".join(history)
    if busy:
        raise LLMUnavailable(
            f"every {provider} model was busy, out of quota or gone: {tried}. Busy is "
            f"temporary on {provider}'s side — try again in a few minutes, or use another "
            "provider with --provider"
        )
    raise LLMUnavailable(
        f"no {provider} model is available: {tried}. Run `pinocchio llm-models` to find one"
    )


class ChainModel:
    """Several providers, tried in order (`--provider auto`).

    Real case (5-6 Oct 2026): Gemini and NVIDIA were each overloaded at different
    moments; with both keys set, one of them usually answers. Each answer still
    records exactly which model produced it, and what was tried first.
    """

    def __init__(self, models: list[JSONModel]) -> None:
        if not models:
            raise ValueError("ChainModel needs at least one model")
        self._models = models

    @property
    def name(self) -> str:
        first, *rest = self._models
        return first.name if not rest else f"{first.name} (then {', '.join(m.name for m in rest)})"

    @property
    def thinking(self) -> str:
        return self._models[0].thinking

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any]) -> LLMResponse:
        history: list[str] = []
        for index, model in enumerate(self._models):
            try:
                response = model.generate_json(system, prompt, schema)
            except LLMBadOutput:
                raise  # an answer came back; judging it is the check's job, not a reason to switch
            except LLMError as exc:
                if index == len(self._models) - 1:
                    if history:
                        raise LLMUnavailable(
                            "no provider answered: "
                            + "; ".join([*history, f"{model.name}: {_problem(exc)}"])
                        ) from exc
                    raise
                history.append(f"{model.name}: {_problem(exc)[:160]}")
                continue
            return dataclasses.replace(response, fallback_from=(*history, *response.fallback_from))
        raise AssertionError("unreachable: the loop always returns or raises")


def _problem(exc: Exception) -> str:
    """The reason without the 'model request failed (HTTP n):' wrapper, to avoid repeats."""
    return str(getattr(exc, "problem", "") or exc)


def strip_fences(text: str) -> str:
    """Accept ```json ... ``` wrapping, which some models add despite being asked not to."""
    match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.DOTALL)
    return match.group(1) if match else text


def extract_json_object(text: str) -> dict[str, Any] | None:
    """The JSON object in a model's reply, tolerating fences and text around it."""
    cleaned = strip_fences(text.strip())
    try:
        whole = json.loads(cleaned)
    except ValueError:
        whole = None
    if isinstance(whole, dict):
        return whole
    decoder = json.JSONDecoder()
    for start in (i for i, ch in enumerate(cleaned) if ch == "{"):
        try:
            found, _end = decoder.raw_decode(cleaned, start)
        except ValueError:
            continue
        if isinstance(found, dict):
            return found
    return None
