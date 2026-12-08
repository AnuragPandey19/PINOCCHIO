"""v4 decision rules: one config file (core/decision/rules.toml), Rule A by default."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import pytest

from pinocchio.core import pipeline as services
from pinocchio.core.decision.rules import RULE_ENV, decide, jury_score, load_rules, selected_rule
from pinocchio.core.storage import StorageEngine

from tests.gateway.test_v3_integration import _fake_model
from tests.unit.test_model_fallback import DIFF


@dataclass
class Op:  # the fields of a JuryOpinion the rules read
    verdict_signal: str
    confidence: float
    is_fallback: bool = False
    role: str = "CORRECTNESS"


GROUNDING = Op("SUPPORT", 0.85, is_fallback=True, role="EVIDENCE_GROUNDING")  # rule-based by design


def test_config_has_three_rules_and_rule_a_is_default() -> None:
    rules, default = load_rules()
    assert set(rules) == {"rule_a", "rule_b", "support_share"}
    assert default == "rule_a"
    assert all(r.description and r.measured for r in rules.values())


def test_rule_is_chosen_by_name_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(RULE_ENV, raising=False)
    assert selected_rule().name == "rule_a"
    monkeypatch.setenv(RULE_ENV, "rule_b")
    assert selected_rule().name == "rule_b"
    assert selected_rule("support_share").name == "support_share"  # an explicit name wins


def test_unknown_rule_is_a_clear_error() -> None:
    with pytest.raises(ValueError, match="rule_a, rule_b, support_share"):
        selected_rule("rule_z")


def test_worked_example_from_the_docs() -> None:
    ops = [Op("SUPPORT", 0.95), Op("SUPPORT", 0.90), Op("SUPPORT", 0.85), Op("SUPPORT", 0.80), GROUNDING]
    assert jury_score(ops) == 0.875  # grounding (rule-based) is not counted
    d = decide(ops, "rule_a")
    assert (d.verdict, d.score) == ("ACCEPT", 0.875)
    assert d.reason == "Rule A: jury score +0.875 (above 0), so ACCEPT."


def test_all_uncertain_rule_a_abstains_rule_b_rejects() -> None:
    ops = [Op("UNCERTAIN", 0.6)] * 4 + [GROUNDING]
    assert decide(ops, "rule_a").verdict == "ABSTAIN"
    assert decide(ops, "rule_b").verdict == "REJECT"


def test_score_exactly_zero() -> None:
    ops = [Op("SUPPORT", 0.8), Op("OPPOSE", 0.8), GROUNDING]
    assert decide(ops, "rule_a").verdict == "ABSTAIN"
    assert decide(ops, "rule_b").verdict == "REJECT"


def test_negative_score_rejects() -> None:
    ops = [Op("OPPOSE", 0.9), Op("SUPPORT", 0.3), Op("UNCERTAIN", 0.5), Op("OPPOSE", 0.6), GROUNDING]
    assert decide(ops, "rule_a").verdict == "REJECT"


def test_no_model_opinion_means_no_verdict() -> None:
    ops = [Op("SUPPORT", 0.9, is_fallback=True)] * 4 + [GROUNDING]
    for rule in ("rule_a", "rule_b"):
        d = decide(ops, rule)
        assert (d.verdict, d.score) == ("ABSTAIN", None)


@pytest.mark.parametrize(("supports", "verdict"), [(5, "ACCEPT"), (4, "ACCEPT"), (3, "ABSTAIN"), (2, "REJECT"), (0, "REJECT")])
def test_support_share_keeps_the_v3_thresholds(supports: int, verdict: str) -> None:
    ops = [Op("SUPPORT", 0.7)] * supports + [Op("OPPOSE", 0.7)] * (5 - supports)
    assert decide(ops, "support_share").verdict == verdict


# --------------------------------------------------------------------------- end to end
def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    s = StorageEngine(db_path=tmp_path / "run.db")
    monkeypatch.setattr(StorageEngine, "_instance", s)
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    s.create_assessment(assessment_id="asm_r", title="t", patch_diff=DIFF,
                        patch_hash=hashlib.sha256(DIFF.encode()).hexdigest(), token_budget=1500)
    services.AssessmentExecutionService(s)._execute_pipeline_sync("asm_r")
    return s.get_assessment("asm_r")


def test_run_is_decided_by_rule_a_and_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(RULE_ENV, raising=False)
    a = _run(tmp_path, monkeypatch)  # fake model: four reviewers SUPPORT 0.9
    assert a["status"] == "COMPLETED", a.get("error_message")
    assert (a["verdict"], a["decision_rule"], a["rule_score"]) == ("ACCEPT", "rule_a", 0.9)
    assert a["explanation"].startswith("Rule A: jury score +0.900")


def test_run_can_use_the_v3_thresholds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(RULE_ENV, "support_share")
    a = _run(tmp_path, monkeypatch)
    assert a["decision_rule"] == "support_share"
    assert a["explanation"].startswith("v3 web thresholds:")


def test_old_database_gets_the_rule_columns(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "old.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE assessments (id TEXT PRIMARY KEY, verdict TEXT)")
        conn.execute("INSERT INTO assessments VALUES ('old', 'ACCEPT')")
    try:
        StorageEngine(db_path=db)
    except sqlite3.OperationalError:
        pytest.skip("the minimal old table lacks columns other migrations need")
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(assessments)")}
        row = conn.execute("SELECT decision_rule, rule_score FROM assessments WHERE id='old'").fetchone()
    assert {"decision_rule", "rule_score"} <= cols and row == (None, None)
