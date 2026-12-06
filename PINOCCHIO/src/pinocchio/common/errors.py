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


# ---------------------------------------------------------------------------
# GitHub gateway errors (mid-sem).
#
# The gateway is the only part of the system that talks to GitHub, so it is the
# only part that can fail in GitHub-shaped ways. Each failure gets its own type
# because the CLI tells the user something different for each one: a bad token
# means "log in again", a rate limit means "wait until HH:MM", a 404 means "check
# the link, or your token cannot see this private repository".
# ---------------------------------------------------------------------------


class GatewayError(PinocchioError):
    """Base class for every failure inside the GitHub gateway."""


class InvalidGitHubLink(GatewayError):
    """The text the user gave is not a GitHub pull-request or repository link."""

    def __init__(self, text: str, expected: str) -> None:
        self.text = text
        self.expected = expected
        super().__init__(f"{text!r} is not a valid GitHub link; expected {expected}")


class GitHubAuthError(GatewayError):
    """GitHub rejected the token (HTTP 401): wrong, expired, or revoked."""


class GitHubNotFound(GatewayError):
    """GitHub answered 404.

    GitHub deliberately returns 404, not 403, for a private repository the caller
    cannot see, so this error cannot tell "does not exist" from "no access". The
    message says both, because guessing would send the user down the wrong path.
    """

    def __init__(self, path: str, authenticated: bool) -> None:
        self.path = path
        self.authenticated = authenticated
        hint = (
            "check the link, or check that your token can read this repository"
            if authenticated
            else "check the link; if the repository is private, run `pinocchio login` first"
        )
        super().__init__(f"GitHub returned 404 for {path}: {hint}")


class GitHubRateLimited(GatewayError):
    """GitHub refused the request because the hourly request allowance is used up.

    Carries the reset time so the CLI can tell the user exactly when to retry.
    """

    def __init__(self, reset_epoch: int | None, authenticated: bool) -> None:
        self.reset_epoch = reset_epoch
        self.authenticated = authenticated
        allowance = "5,000 per hour (logged in)" if authenticated else "60 per hour (anonymous)"
        super().__init__(f"GitHub rate limit reached — allowance is {allowance}")


class GitHubRequestFailed(GatewayError):
    """Any other GitHub failure: a 403, a 5xx after retries, or a network error.

    `status` is None when no HTTP response arrived at all (DNS failure, timeout).
    """

    def __init__(self, path: str, status: int | None, problem: str) -> None:
        self.path = path
        self.status = status
        self.problem = problem
        code = f"HTTP {status}" if status is not None else "no response"
        super().__init__(f"GitHub request {path} failed ({code}): {problem}")


class PatchDoesNotApply(GatewayError):
    """A patch file does not match the repository at the chosen base commit.

    Raised rather than warned about because verifying a patch against the wrong
    version of the code produces a confident answer about the wrong question
    (`Rules.md` R4.1: fail loudly at the boundary).
    """

    def __init__(self, base_commit: str, problems: list[str]) -> None:
        self.base_commit = base_commit
        self.problems = problems
        listed = "; ".join(problems[:5])
        more = f" (and {len(problems) - 5} more)" if len(problems) > 5 else ""
        super().__init__(
            f"patch does not match the repository at {base_commit[:12]}: {listed}{more}"
        )


# ---------------------------------------------------------------------------
# LLM errors (mid-sem). Same idea as the gateway errors: every way a model call
# can fail gets a name, so the CLI can say exactly what to do about it.
# ---------------------------------------------------------------------------


class LLMError(PinocchioError):
    """Base class for every failure talking to the language model."""


class LLMKeyMissing(LLMError):
    """No API key is configured on this machine."""


class LLMAuthError(LLMError):
    """The provider rejected the API key (wrong, revoked, or not enabled)."""


class LLMQuotaError(LLMError):
    """Too many requests, or the free-tier quota is used up (HTTP 429), after retries."""


class LLMRequestFailed(LLMError):
    """Any other failure: bad request (400), unknown model (404), server error, network."""

    def __init__(self, status: int | None, problem: str) -> None:
        self.status = status
        self.problem = problem
        code = f"HTTP {status}" if status is not None else "no response"
        super().__init__(f"model request failed ({code}): {problem}")


class LLMUnavailable(LLMError):
    """Every model tried was overloaded or out of quota. Temporary, on the provider's side."""


class LLMBadOutput(LLMError):
    """The model answered, but not with usable JSON of the requested shape.

    Never fatal for a verification: the check that got it returns UNCLEAR with this
    error recorded, so the instance stays in the results instead of vanishing.
    Carries the raw answer and the token usage, because those tokens were still
    spent and the cost report must include them.
    """

    def __init__(self, problem: str, raw: str = "", usage: dict[str, int] | None = None) -> None:
        self.problem = problem
        self.raw = raw
        self.usage = usage or {}
        super().__init__(f"unusable model answer: {problem}")
