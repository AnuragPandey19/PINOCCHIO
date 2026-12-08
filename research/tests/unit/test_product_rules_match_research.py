"""Rule A and Rule B in the product must be exactly the rules the frozen v3 numbers used.

The research versions (benchmark/rules.py) read stored records; the product versions
(core/decision/rules.py) read live opinions. Same answer on 2,000 random juries, or this fails.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from pinocchio.core.decision.rules import decide
from pinocchio_research.benchmark.rules import rule_a, rule_b


@dataclass
class Op:
    verdict_signal: str
    confidence: float
    is_fallback: bool = False


def _record(ops: list[Op]) -> dict:
    """What benchmark/runner.py stores for a run (same model_score formula and rounding)."""
    signed = [(o.confidence if o.verdict_signal == "SUPPORT" else -o.confidence if o.verdict_signal == "OPPOSE" else 0.0)
              for o in ops if not o.is_fallback]
    return {
        "model_score": round(sum(signed) / len(signed), 4) if signed else None,
        "opinions": [{"signal": o.verdict_signal, "from_model": not o.is_fallback} for o in ops],
    }


def test_rules_agree_on_random_juries() -> None:
    rnd = random.Random(42)
    for _ in range(2000):
        ops = [Op(rnd.choice(["SUPPORT", "OPPOSE", "UNCERTAIN"]), rnd.choice([0.0, 0.3, 0.5, 0.6, 0.75, 0.8, 0.9, 1.0]),
                  is_fallback=rnd.random() < 0.1) for _ in range(4)]
        ops.append(Op("SUPPORT", 0.85, is_fallback=True))  # the rule-based grounding juror
        rec = _record(ops)
        assert decide(ops, "rule_a").verdict == rule_a(rec), (ops, rec)
        assert decide(ops, "rule_b").verdict == rule_b(rec), (ops, rec)
