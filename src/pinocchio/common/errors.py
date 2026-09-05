"""Domain exceptions for PINOCCHIO.

Owner: Anurag (`common/`).

Why this module exists: `Rules.md` R4.4 forbids raising a bare `ValueError` for a
domain condition. A caller that wants to handle "the agent ran out of budget"
differently from "the index was never built" needs distinct types to catch, and a
bare `except` (R4.2) is banned — so every domain failure must be nameable.

The convention used throughout the project:

* **Domain conditions** — something the system legitimately encounters at runtime
  and may want to handle — raise one of the exceptions defined here.
* **Contract violations** — a caller passing a negative token count, a budget below
  zero — raise the builtin `ValueError`. These are programming errors; catching
  them is never correct and giving them a domain name would invite that.
"""

from __future__ import annotations


class PinocchioError(Exception):
    """Base class for every domain error raised by this project.

    Exists so an adapter (CLI, bot, demo) can catch everything the library
    raises deliberately without also catching genuine bugs.
    """


class BudgetExceeded(PinocchioError):
    """A charge was attempted that the remaining budget cannot cover.

    Carries the numbers rather than only a message because the agent loop and the
    run record both need them, and re-parsing a formatted string is how that kind
    of information gets lost.

    Note that a raised `BudgetExceeded` leaves the ledger *unchanged*: a failed
    charge must never partially spend. See `BudgetLedger.charge`.
    """

    def __init__(self, requested: int, remaining: int, reason: str) -> None:
        self.requested = requested
        self.remaining = remaining
        self.reason = reason
        super().__init__(
            f"cannot charge {requested} tokens for {reason!r}: only {remaining} remaining"
        )


class IndexNotBuilt(PinocchioError):
    """A repository index was requested that has not been built or cached.

    Raised at the boundary rather than triggering a build, because building an
    index inside a verification would charge indexing time to a measurement that
    is supposed to be about token cost (`Rules.md` R4.1: fail loudly at the
    boundary).
    """

    def __init__(self, repo: str, commit: str) -> None:
        self.repo = repo
        self.commit = commit
        super().__init__(f"no index for {repo}@{commit}; build it before verifying")


class InstanceMalformed(PinocchioError):
    """A dataset instance is missing a field the project requires, or contradicts itself.

    Raised during dataset construction and loading, never mid-verification. An
    instance that cannot be trusted must not silently become a data point
    (`Rules.md` R3.6: failures are counted, not hidden).
    """

    def __init__(self, instance_id: str, problem: str) -> None:
        self.instance_id = instance_id
        self.problem = problem
        super().__init__(f"instance {instance_id!r} is malformed: {problem}")


class ToolExecutionError(PinocchioError):
    """A tool call failed during an agent step.

    This is the one domain error the agent loop is expected to *survive*: per
    `Rules.md` R4.1 a single failing tool call is recorded, charged nothing, and
    the loop continues. It never propagates out of `verify()` (R4.3).
    """

    def __init__(self, tool: str, tool_args: dict[str, object], problem: str) -> None:
        self.tool = tool
        # Named `tool_args`, not `args`: `BaseException.args` already exists and is
        # a tuple. Shadowing it would break `repr()` on the exception and every
        # tool that pickles one across a process boundary.
        self.tool_args = tool_args
        self.problem = problem
        super().__init__(f"tool {tool!r} failed with args {tool_args!r}: {problem}")
