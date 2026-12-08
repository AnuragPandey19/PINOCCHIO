"""Frozen decision rules (benchmark/rules.py) - behaviour pinned so it cannot drift after the freeze."""

from __future__ import annotations

from pinocchio_research.benchmark.metrics import summarise
from pinocchio_research.benchmark.rules import RULES_VERSION, all_model_uncertain, rule_a, rule_b

GROUNDING = {"role": "EVIDENCE_GROUNDING", "signal": "OPPOSE", "confidence": 0.8, "from_model": False}


def rec(signals: list[str], score: float, label: str = "correct", verdict: str = "REJECT") -> dict:
    ops = [{"role": f"R{i}", "signal": s, "confidence": 0.9, "from_model": True} for i, s in enumerate(signals)]
    return {"status": "ok", "label": label, "benchmark": "Defects4j", "verdict": verdict,
            "support_share": 0.0, "model_score": score, "opinions": ops + [GROUNDING], "seconds": 1.0}


def test_version_is_frozen() -> None:
    assert RULES_VERSION == "rules-v1-2026-12-05"


def test_all_uncertain_abstains_under_a_and_rejects_under_b() -> None:
    r = rec(["UNCERTAIN"] * 4, 0.0)
    assert all_model_uncertain(r) and rule_a(r) == "ABSTAIN" and rule_b(r) == "REJECT"


def test_sign_of_model_score_decides() -> None:
    assert rule_a(rec(["SUPPORT", "UNCERTAIN", "UNCERTAIN", "UNCERTAIN"], 0.225)) == "ACCEPT"
    assert rule_a(rec(["OPPOSE", "UNCERTAIN", "UNCERTAIN", "UNCERTAIN"], -0.225)) == "REJECT"
    assert rule_b(rec(["OPPOSE", "UNCERTAIN", "UNCERTAIN", "UNCERTAIN"], -0.225)) == "REJECT"


def test_cancelling_votes_abstain_under_a() -> None:
    assert rule_a(rec(["SUPPORT", "OPPOSE", "UNCERTAIN", "UNCERTAIN"], 0.0)) == "ABSTAIN"


def test_rule_based_grounding_juror_is_ignored() -> None:
    # the old pipeline rejected this patch only because of the fixed OPPOSE 0.8 juror
    assert rule_a(rec(["SUPPORT"] * 4, 0.9, verdict="REJECT")) == "ACCEPT"


def test_no_model_opinion_abstains() -> None:
    r = {"status": "ok", "label": "correct", "model_score": None, "opinions": [GROUNDING], "verdict": "REJECT"}
    assert rule_a(r) == "ABSTAIN" and rule_b(r) == "ABSTAIN"


def test_summarise_applies_the_given_rule() -> None:
    rs = [rec(["SUPPORT"] * 4, 0.9), rec(["UNCERTAIN"] * 4, 0.0, label="overfitting")]
    assert summarise(rs)["verdicts"] == {"REJECT": 2}
    assert summarise(rs, rule_a)["verdicts"] == {"ACCEPT": 1, "ABSTAIN": 1}
    assert summarise(rs, rule_b)["selective_accuracy"]["value"] == 1.0


def test_errored_patches_are_retried_and_the_last_line_wins(tmp_path) -> None:
    import json

    from pinocchio_research.benchmark.runner import done_ids, latest_per_patch

    f = tmp_path / "results.jsonl"
    lines = [{"patch_id": "a", "status": "error"}, {"patch_id": "b", "status": "ok"}, {"patch_id": "a", "status": "ok"}]
    f.write_text("\n".join(json.dumps(x) for x in lines[:2]) + "\n", encoding="utf-8")
    assert done_ids(f) == {"b"}  # 'a' errored, so it is judged again
    assert [r["status"] for r in latest_per_patch(lines) if r["patch_id"] == "a"] == ["ok"]
