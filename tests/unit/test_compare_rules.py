"""Every rule's verdict from the same stored votes, with the pipeline's model-failure guard."""

from __future__ import annotations

from types import SimpleNamespace

from pinocchio.core.decision.rules import compare_rules, load_rules


def _op(role: str, signal: str, conf: float, fallback: bool = False) -> SimpleNamespace:
    return SimpleNamespace(role=role, verdict_signal=signal, confidence=conf, is_fallback=fallback)


# the votes of the commons-lang #1919 run: four model SUPPORTs, a rule-based OPPOSE
RUN_1919 = [_op("PATCH_INTENT", "SUPPORT", 0.95), _op("CORRECTNESS", "SUPPORT", 0.90),
            _op("OVERFITTING", "SUPPORT", 0.95), _op("EDGE_CASE", "SUPPORT", 0.85),
            _op("EVIDENCE_GROUNDING", "OPPOSE", 0.80, fallback=True)]


def test_every_rule_is_listed_once() -> None:
    rules, _ = load_rules()
    assert [r["rule"] for r in compare_rules(RUN_1919)] == list(rules)


def test_1919_votes() -> None:
    by = {r["rule"]: r for r in compare_rules(RUN_1919)}
    assert by["rule_a"]["verdict"] == "ACCEPT" and by["rule_a"]["score"] == 0.9125  # grounding vote not counted
    assert by["rule_b"]["verdict"] == "ACCEPT"
    assert by["support_share"]["score"] == 0.8  # 4 of 5 votes, grounding counted, as in v3
    assert by["support_share"]["verdict"] == "ACCEPT"


def test_rule_b_rejects_what_rule_a_leaves_undecided() -> None:
    unsure = [_op(r, "UNCERTAIN", 0.6) for r in ("PATCH_INTENT", "CORRECTNESS", "OVERFITTING", "EDGE_CASE")]
    by = {r["rule"]: r["verdict"] for r in compare_rules(unsure)}
    assert by["rule_a"] == "ABSTAIN" and by["rule_b"] == "REJECT"


def test_no_rule_decides_when_the_model_was_not_used() -> None:
    ops = RUN_1919[:3] + [_op("EDGE_CASE", "SUPPORT", 0.8, fallback=True)] + RUN_1919[4:]
    out = compare_rules(ops)
    assert {r["verdict"] for r in out} == {"ABSTAIN"} and all(r["score"] is None for r in out)
    assert "model was not used for 1" in out[0]["reason"]
