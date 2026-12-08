"""Choosing which model answers - one place, so the app, scripts and tests agree.

Owner: Anurag (`llm/`).

    PINOCCHIO_LLM_PROVIDER = custom | nvidia | gemini | auto | off

Unset means "auto": your own server if PINOCCHIO_LLM_BASE_URL is set, else NVIDIA if
NVIDIA_API_KEY is set, else Gemini if GEMINI_API_KEY is set, else no model.

"No model" is a real answer, not an error: the pipeline then runs its rule-based
jury and RECORDS that no model was used, so a rule verdict can never be mistaken
for a model verdict in the results.
"""

from __future__ import annotations

import os

from pinocchio.core.errors import LLMError
from pinocchio.jury.llm import custom, gemini, nvidia
from pinocchio.jury.llm.base import JSONModel

PROVIDER_ENV = "PINOCCHIO_LLM_PROVIDER"
PROVIDERS = ("custom", "nvidia", "gemini", "auto", "off")


def resolve_provider(explicit: str | None = None) -> str | None:
    """The provider to use, or None when nothing is configured (or it is switched off)."""
    chosen = (explicit or os.environ.get(PROVIDER_ENV, "")).strip().lower() or "auto"
    if chosen not in PROVIDERS:
        raise LLMError(f"unknown provider {chosen!r}; choose one of: {', '.join(PROVIDERS)}")
    if chosen == "off":
        return None
    if chosen != "auto":
        return chosen
    if custom.is_configured():
        return "custom"
    if any(os.environ.get(v, "").strip() for v in nvidia.KEY_ENV):
        return "nvidia"
    if any(os.environ.get(v, "").strip() for v in gemini.KEY_ENV):
        return "gemini"
    return None


def build_model(provider: str | None = None, model: str | None = None) -> JSONModel | None:
    """The configured model client, or None. Raises only for settings that are wrong."""
    chosen = resolve_provider(provider)
    if chosen is None:
        return None
    if chosen == "custom":
        return custom.from_environment(model)
    if chosen == "nvidia":
        primary = nvidia.resolve_model(model)
        return nvidia.NvidiaClient(
            nvidia.resolve_api_key(), model=primary, fallbacks=nvidia.resolve_fallbacks(primary)
        )
    primary = gemini.resolve_model(model)
    return gemini.GeminiClient(
        gemini.resolve_api_key(), model=primary, fallbacks=gemini.resolve_fallbacks(primary)
    )
