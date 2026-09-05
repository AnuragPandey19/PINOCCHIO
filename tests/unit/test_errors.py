"""Tests for the domain exceptions.

`Rules.md` R4.2 bans bare `except`, which only works if every domain failure has a
specific type worth catching, and R4.4 requires those types to carry their context
rather than only a formatted message. These tests pin both.
"""

from __future__ import annotations

import pytest

from pinocchio.common.errors import (
    BudgetExceeded,
    IndexNotBuilt,
    InstanceMalformed,
    PinocchioError,
    ToolExecutionError,
)

ALL_DOMAIN_ERRORS = [BudgetExceeded, IndexNotBuilt, InstanceMalformed, ToolExecutionError]


@pytest.mark.parametrize("error_type", ALL_DOMAIN_ERRORS)
def test_every_domain_error_is_a_pinocchio_error(error_type: type[Exception]) -> None:
    """Adapters catch one base class to separate domain failures from genuine bugs."""
    assert issubclass(error_type, PinocchioError)


def test_budget_exceeded_carries_the_numbers() -> None:
    error = BudgetExceeded(requested=500, remaining=120, reason="read_function")
    assert (error.requested, error.remaining, error.reason) == (500, 120, "read_function")
    assert "500" in str(error)
    assert "120" in str(error)


def test_index_not_built_names_the_repository_and_commit() -> None:
    error = IndexNotBuilt(repo="astropy/astropy", commit="a1b2c3d")
    assert error.repo == "astropy/astropy"
    assert error.commit == "a1b2c3d"
    assert "astropy/astropy" in str(error)


def test_instance_malformed_names_the_instance_and_the_problem() -> None:
    error = InstanceMalformed(instance_id="ci-042", problem="gold_functions is empty")
    assert error.instance_id == "ci-042"
    assert "gold_functions is empty" in str(error)


def test_tool_execution_error_keeps_arguments_off_the_builtin_args_attribute() -> None:
    """`BaseException.args` is a tuple; shadowing it breaks repr and pickling."""
    error = ToolExecutionError(tool="read_function", tool_args={"name": "f"}, problem="not found")
    assert error.tool_args == {"name": "f"}
    assert isinstance(error.args, tuple)
    assert "read_function" in str(error)
