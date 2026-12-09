"""Decision rules: the jury's opinions -> ACCEPT / REJECT / ABSTAIN.

The rules and their settings live in ``rules.toml`` next to this file, so they can be read,
compared and switched without reading code. Which one is used:

1. ``PINOCCHIO_DECISION_RULE`` if set (``rule_a``, ``rule_b`` or ``support_share``),
2. otherwise ``default`` in ``rules.toml`` (``rule_a``).

Rule A and Rule B are exactly the research rules the v3 numbers were measured with
(``research/pinocchio_research/benchmark/rules.py``); a test checks the two agree on every case.

Example, four model reviewers SUPPORT 0.95, 0.90, 0.85, 0.80:
jury score = (0.95 + 0.90 + 0.85 + 0.80) / 4 = +0.875 -> Rule A: ACCEPT.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from pinocchio.core.calibration_models import CalibratedPrediction, CalibrationMethod
from pinocchio.core.decision.models import DecisionThresholds
from pinocchio.core.decision.policy import DecisionPolicy

RULE_ENV = "PINOCCHIO_DECISION_RULE"
CONFIG_PATH = Path(__file__).with_name("rules.toml")


@dataclass(frozen=True)
class Rule:
    name: str
    label: str
    kind: str  # "jury_score" or "support_share"
    description: str
    measured: str
    abstain_when_all_uncertain: bool = True
    accept_at_or_above: float = 0.70
    reject_at_or_below: float = 0.40


@dataclass(frozen=True)
class RuleDecision:
    verdict: str          # "ACCEPT", "REJECT" or "ABSTAIN"
    rule: Rule
    score: float | None   # the number the rule looked at (jury score or support share)
    reason: str           # one sentence, for people


def load_rules(path: Path = CONFIG_PATH) -> tuple[dict[str, Rule], str]:
    """All rules in the config file, and the name of the default one."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    rules = {name: Rule(name=name, **fields) for name, fields in data["rules"].items()}
    default = data["default"]
    if default not in rules:
        raise ValueError(f"{path.name}: default rule {default!r} is not defined")
    return rules, default


def selected_rule(rule_name: str | None = None) -> Rule:
    """The rule to use: the one asked for, else PINOCCHIO_DECISION_RULE, else the file's default."""
    rules, default = load_rules()
    name = (rule_name or os.environ.get(RULE_ENV, "") or default).strip()
    if name not in rules:
        raise ValueError(f"unknown decision rule {name!r}; choose one of: {', '.join(rules)}")
    return rules[name]


def _signal(o: Any) -> str:
    s = o.verdict_signal
    return s.value if hasattr(s, "value") else str(s)


def jury_score(opinions: Iterable[Any]) -> float | None:
    """Average signed confidence of the opinions the model gave (rule-based ones excluded).

    Rounded to 4 places, exactly as the research runner stored it. None when the model gave none.
    """
    signed = []
    for o in opinions:
        if o.is_fallback:
            continue
        sig = _signal(o)
        signed.append(o.confidence if sig == "SUPPORT" else -o.confidence if sig == "OPPOSE" else 0.0)
    return round(sum(signed) / len(signed), 4) if signed else None


def decide(opinions: Iterable[Any], rule_name: str | None = None) -> RuleDecision:
    """Apply one rule to a jury's opinions (JuryOpinion objects)."""
    ops = list(opinions)
    rule = selected_rule(rule_name)

    if rule.kind == "support_share":
        share = sum(1 for o in ops if _signal(o) == "SUPPORT") / max(1, len(ops))
        # Same policy object and thresholds the v3 web pipeline used, so verdicts are identical.
        verdict = DecisionPolicy(
            thresholds=DecisionThresholds(tau_low=rule.reject_at_or_below, tau_high=rule.accept_at_or_above)
        ).decide(
            calibrated_prediction=CalibratedPrediction(
                uncalibrated_soft_score=share, p_correct=share, calibration_method=CalibrationMethod.UNCALIBRATED
            ),
            fused_report=None,
        ).verdict.value
        return RuleDecision(verdict, rule, round(share, 4),
                            f"{rule.label}: {round(share * len(ops))} of {len(ops)} opinions say SUPPORT "
                            f"(support share {share:.2f}), so {_word(verdict)}.")

    if rule.kind != "jury_score":
        raise ValueError(f"rule {rule.name!r} has unknown kind {rule.kind!r}")
    model_ops = [o for o in ops if not o.is_fallback]
    score = jury_score(model_ops)
    if score is None:
        return RuleDecision("ABSTAIN", rule, None, f"{rule.label}: no opinion came from the model, so no verdict.")
    if rule.abstain_when_all_uncertain and all(_signal(o) == "UNCERTAIN" for o in model_ops):
        return RuleDecision("ABSTAIN", rule, score,
                            f"{rule.label}: every model reviewer was UNCERTAIN, so no verdict.")
    if score > 0:
        verdict = "ACCEPT"
    elif score < 0 or not rule.abstain_when_all_uncertain:
        verdict = "REJECT"  # Rule B: anything not positive is a rejection
    else:
        verdict = "ABSTAIN"
    return RuleDecision(verdict, rule, score,
                        f"{rule.label}: jury score {score:+.3f} "
                        f"({'above' if score > 0 else 'below' if score < 0 else 'exactly'} 0), so {_word(verdict)}.")


def _word(verdict: str) -> str:
    return {"ACCEPT": "ACCEPT", "REJECT": "REJECT"}.get(verdict, "no verdict")


GROUNDING_ROLE = "EVIDENCE_GROUNDING"


def compare_rules(opinions: Iterable[Any]) -> list[dict[str, Any]]:
    """What every rule in rules.toml would decide from the same stored opinions (no model call).

    Applies the same safety rule as the pipeline: if the model did not answer for one of the
    reviewers (a fallback opinion that is not the rule-based grounding check), no rule decides.

    Example, the #1919 run: Rule A ACCEPT (+0.912), Rule B ACCEPT (+0.912), v3 thresholds
    ACCEPT (support share 0.80, counting the rule-based check as a vote).
    """
    ops = list(opinions)
    model_fell_back = [o for o in ops if _role(o) != GROUNDING_ROLE and o.is_fallback]
    rules, _default = load_rules()
    out = []
    for name, rule in rules.items():
        if model_fell_back:
            out.append({"rule": name, "label": rule.label, "kind": rule.kind, "verdict": "ABSTAIN", "score": None,
                        "reason": f"No verdict: the model was not used for {len(model_fell_back)} reviewer(s).",
                        "measured": rule.measured})
            continue
        d = decide(ops, name)
        out.append({"rule": name, "label": rule.label, "kind": rule.kind, "verdict": d.verdict, "score": d.score,
                    "reason": d.reason, "measured": rule.measured})
    return out


def _role(o: Any) -> str:
    r = o.role
    return r.value if hasattr(r, "value") else str(r)
