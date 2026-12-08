"""Tests for `BudgetLedger`.

`Rules.md` R6.1 requires, specifically: overspend is impossible, history is
accurate, and the edge case at exactly zero remaining behaves. `Phases.md` Phase 0
makes those an exit criterion.

These are the most important tests in the project at this stage. Every cost number
PINOCCHIO ever reports comes out of this class, and no downstream test can detect
a ledger that quietly under-charges.
"""

from __future__ import annotations

import contextlib

import pytest

from pinocchio.core.errors import BudgetExceeded, PinocchioError
from pinocchio_research.legacy.ledger import BudgetLedger


class TestConstruction:
    def test_new_ledger_has_spent_zero_and_full_remaining(self) -> None:
        ledger = BudgetLedger(1000)
        assert ledger.budget == 1000
        assert ledger.spent == 0
        assert ledger.remaining == 1000
        assert ledger.history() == []

    def test_zero_budget_is_legitimate(self) -> None:
        """The zero-budget point is the leftmost point of the headline curve."""
        ledger = BudgetLedger(0)
        assert ledger.remaining == 0
        assert ledger.can_afford(0) is True
        assert ledger.can_afford(1) is False

    def test_negative_budget_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="budget must be >= 0"):
            BudgetLedger(-1)


class TestCanAfford:
    def test_affordable_and_unaffordable(self) -> None:
        ledger = BudgetLedger(100)
        assert ledger.can_afford(0) is True
        assert ledger.can_afford(99) is True
        assert ledger.can_afford(100) is True
        assert ledger.can_afford(101) is False

    def test_can_afford_does_not_spend(self) -> None:
        ledger = BudgetLedger(100)
        ledger.can_afford(50)
        assert ledger.spent == 0
        assert ledger.history() == []

    def test_negative_query_is_a_contract_violation(self) -> None:
        ledger = BudgetLedger(100)
        with pytest.raises(ValueError, match="tokens must be >= 0"):
            ledger.can_afford(-1)


class TestCharging:
    def test_charge_reduces_remaining(self) -> None:
        ledger = BudgetLedger(1000)
        ledger.charge(250, "read_function")
        assert ledger.spent == 250
        assert ledger.remaining == 750

    def test_charging_exactly_to_zero_succeeds(self) -> None:
        """The boundary case R6.1 calls out by name."""
        ledger = BudgetLedger(500)
        ledger.charge(500, "full context")
        assert ledger.spent == 500
        assert ledger.remaining == 0
        assert ledger.can_afford(0) is True
        assert ledger.can_afford(1) is False

    def test_charging_to_zero_in_several_steps(self) -> None:
        ledger = BudgetLedger(100)
        ledger.charge(40, "a")
        ledger.charge(35, "b")
        ledger.charge(25, "c")
        assert ledger.remaining == 0
        assert ledger.spent == 100

    def test_charging_zero_tokens_is_allowed_and_recorded(self) -> None:
        """A tool can legitimately return nothing; the step still happened."""
        ledger = BudgetLedger(100)
        ledger.charge(0, "search_code returned no results")
        assert ledger.spent == 0
        assert ledger.history() == [(0, "search_code returned no results")]

    def test_negative_charge_is_a_contract_violation(self) -> None:
        """Un-spending would let a caller manufacture budget."""
        ledger = BudgetLedger(100)
        with pytest.raises(ValueError, match="tokens must be >= 0"):
            ledger.charge(-10, "refund")
        assert ledger.spent == 0

    @pytest.mark.parametrize("reason", ["", "   ", "\n\t"])
    def test_charge_requires_a_reason(self, reason: str) -> None:
        """An unattributed charge makes the cost breakdown impossible to produce."""
        ledger = BudgetLedger(100)
        with pytest.raises(ValueError, match="non-empty"):
            ledger.charge(10, reason)
        assert ledger.spent == 0


class TestOverspendIsImpossible:
    def test_charge_beyond_budget_raises(self) -> None:
        ledger = BudgetLedger(100)
        with pytest.raises(BudgetExceeded):
            ledger.charge(101, "too much")

    def test_one_token_over_the_line_raises(self) -> None:
        ledger = BudgetLedger(100)
        ledger.charge(100, "everything")
        with pytest.raises(BudgetExceeded):
            ledger.charge(1, "one more")

    def test_failed_charge_does_not_mutate_the_ledger(self) -> None:
        """A partial spend on the way to an exception would break the audit trail."""
        ledger = BudgetLedger(100)
        ledger.charge(60, "first")
        with pytest.raises(BudgetExceeded):
            ledger.charge(50, "second")
        assert ledger.spent == 60
        assert ledger.remaining == 40
        assert ledger.history() == [(60, "first")]

    def test_exception_carries_the_numbers(self) -> None:
        ledger = BudgetLedger(100)
        ledger.charge(90, "first")
        with pytest.raises(BudgetExceeded) as excinfo:
            ledger.charge(25, "read_function")
        assert excinfo.value.requested == 25
        assert excinfo.value.remaining == 10
        assert excinfo.value.reason == "read_function"

    def test_budget_exceeded_is_a_pinocchio_error(self) -> None:
        """Adapters catch `PinocchioError` to separate domain failures from bugs."""
        assert issubclass(BudgetExceeded, PinocchioError)

    @pytest.mark.parametrize("budget", [0, 1, 7, 100, 4000, 16000])
    def test_no_sequence_of_charges_can_overspend(self, budget: int) -> None:
        """Property check: whatever is charged, `spent` never exceeds `budget`.

        Deliberately charges without checking `can_afford` first, so the ledger's
        own refusal is what is being tested rather than the caller's politeness.
        """
        ledger = BudgetLedger(budget)
        for amount in (1, 3, 7, 50, 999, 1, 4000):
            with contextlib.suppress(BudgetExceeded):
                ledger.charge(amount, f"step-{amount}")
            assert ledger.spent <= budget
            assert ledger.remaining >= 0


class TestHistory:
    def test_history_records_every_successful_charge_in_order(self) -> None:
        ledger = BudgetLedger(1000)
        ledger.charge(100, "read_function")
        ledger.charge(50, "search_code")
        ledger.charge(200, "get_file_outline")
        assert ledger.history() == [
            (100, "read_function"),
            (50, "search_code"),
            (200, "get_file_outline"),
        ]

    def test_history_sums_to_spent(self) -> None:
        ledger = BudgetLedger(1000)
        for amount in (10, 20, 30, 40):
            ledger.charge(amount, "step")
        assert sum(tokens for tokens, _ in ledger.history()) == ledger.spent

    def test_history_excludes_failed_charges(self) -> None:
        ledger = BudgetLedger(100)
        ledger.charge(80, "ok")
        with pytest.raises(BudgetExceeded):
            ledger.charge(80, "rejected")
        assert ledger.history() == [(80, "ok")]

    def test_history_is_a_copy_and_cannot_be_edited_from_outside(self) -> None:
        """The evidence trail is an audit record, not a mutable list."""
        ledger = BudgetLedger(100)
        ledger.charge(10, "real")
        stolen = ledger.history()
        stolen.append((999, "fabricated"))
        assert ledger.history() == [(10, "real")]
        assert ledger.spent == 10


def test_repr_is_informative() -> None:
    ledger = BudgetLedger(100)
    ledger.charge(30, "step")
    assert repr(ledger) == "BudgetLedger(budget=100, spent=30, remaining=70)"
