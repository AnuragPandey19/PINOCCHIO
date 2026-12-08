"""--provider auto: several providers in order (ChainModel)."""

from __future__ import annotations

from typing import Any

import pytest

from pinocchio.core.errors import LLMBadOutput, LLMError, LLMUnavailable
from pinocchio.jury.llm.base import ChainModel, LLMResponse


class Stub:
    def __init__(self, name: str, outcome: LLMResponse | Exception) -> None:
        self.name = name
        self.thinking = "on"
        self.outcome = outcome
        self.calls = 0

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any]) -> LLMResponse:
        del system, prompt, schema
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def _answer(model: str, skipped: tuple[str, ...] = ()) -> LLMResponse:
    return LLMResponse({"verdict": "SUPPORTS"}, "{}", model, {}, 1.0, "stop", skipped)


def test_first_provider_that_answers_wins_and_the_history_is_kept() -> None:
    nvidia = Stub("nemotron", LLMUnavailable("every NVIDIA model was busy"))
    gemini = Stub("gemini-3.8-flash", _answer("gemini-3.7-flash", ("gemini-3.8-flash (busy)",)))
    response = ChainModel([nvidia, gemini]).generate_json("s", "p", {})
    assert response.model == "gemini-3.7-flash"
    assert response.fallback_from == (
        "nemotron: every NVIDIA model was busy",
        "gemini-3.8-flash (busy)",
    )


def test_a_bad_answer_is_not_a_reason_to_switch_provider() -> None:
    nvidia = Stub("nemotron", LLMBadOutput("no JSON"))
    gemini = Stub("gemini", _answer("gemini"))
    with pytest.raises(LLMBadOutput):
        ChainModel([nvidia, gemini]).generate_json("s", "p", {})
    assert gemini.calls == 0


def test_when_no_provider_answers_every_reason_is_listed() -> None:
    chain = ChainModel([Stub("nemotron", LLMError("busy")), Stub("gemini", LLMError("busy too"))])
    with pytest.raises(
        LLMUnavailable, match="no provider answered: nemotron: busy; gemini: busy too"
    ):
        chain.generate_json("s", "p", {})


def test_name_and_thinking() -> None:
    chain = ChainModel([Stub("a", _answer("a")), Stub("b", _answer("b"))])
    assert chain.name == "a (then b)"
    assert chain.thinking == "on"
