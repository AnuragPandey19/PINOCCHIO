"""Logging in: where the GitHub token comes from, and where it is kept.

Owner: Anurag (`gateway/`).

GitHub stopped accepting username + password from programs in 2021. A program
proves who it is with a *token*: a long random string the user creates on GitHub
(Settings -> Developer settings -> Personal access tokens) that works like a
password with limited powers and can be revoked at any time.

Where the token is looked for, first match wins:

1. environment variable `PINOCCHIO_GITHUB_TOKEN`
2. environment variable `GITHUB_TOKEN` (what CI systems and the `gh` tool use)
3. the file written by `pinocchio login`: `~/.pinocchio/credentials.json`

Environment variables win so that a CI job or a teammate's shell can override a
saved login without deleting it.

Safety rules this module enforces:

* the token is never written anywhere except the credentials file;
* the credentials file lives in the user's home folder, never inside the project
  folder, so it cannot be committed to git by accident;
* the token is never printed in full — only `mask()`ed.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pinocchio.core.errors import GatewayError
from pinocchio.ingest.github.client import GitHubClient

ENV_VARS = ("PINOCCHIO_GITHUB_TOKEN", "GITHUB_TOKEN")
HOME_ENV = "PINOCCHIO_HOME"
"""Overrides the config folder. Used by tests so they never touch the real home folder."""


@dataclass(frozen=True)
class TokenSource:
    """A token plus where it was found — the CLI shows the 'where', never the token."""

    token: str
    origin: str


@dataclass(frozen=True)
class GitHubIdentity:
    """Who a token belongs to, as GitHub reports it."""

    login: str
    name: str | None
    scopes: tuple[str, ...]
    """Permission scopes of a classic token. Empty for fine-grained tokens, which
    GitHub does not describe in this header."""
    rate_limit_remaining: int | None


def config_dir() -> Path:
    override = os.environ.get(HOME_ENV)
    return Path(override) if override else Path.home() / ".pinocchio"


def credentials_path() -> Path:
    return config_dir() / "credentials.json"


def mask(token: str) -> str:
    """'ghp_abcdefgh12345678' -> 'ghp_…5678'. Enough to recognise, useless to steal."""
    if len(token) <= 8:
        return "…"
    prefix = token.split("_", 1)[0] + "_" if "_" in token[:12] else token[:4]
    return f"{prefix}…{token[-4:]}"


def clean_token(raw: str) -> str:
    """Strip the whitespace a copy-paste drags along; refuse anything that cannot be a token."""
    token = raw.strip()
    if not token:
        raise GatewayError("the token is empty")
    if any(ch.isspace() for ch in token):
        raise GatewayError("the token contains spaces — paste only the token itself")
    return token


def resolve_token() -> TokenSource | None:
    """Find the token to use, or None to make anonymous requests (60 per hour)."""
    for var in ENV_VARS:
        value = os.environ.get(var, "").strip()
        if value:
            return TokenSource(value, f"environment variable {var}")
    path = credentials_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GatewayError(
            f"cannot read saved login at {path} ({exc}) — run `pinocchio logout` then "
            "`pinocchio login`"
        ) from exc
    token = data.get("github_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token.strip():
        raise GatewayError(f"saved login at {path} has no token — run `pinocchio login` again")
    return TokenSource(token.strip(), f"saved login ({path})")


def verify_token(client: GitHubClient) -> GitHubIdentity:
    """Ask GitHub who this token belongs to. Fails with GitHubAuthError if it is bad.

    This is the whole of "logging in": a token is valid exactly when GitHub accepts
    it here. Nothing is saved until this succeeds.
    """
    response = client.request("/user")
    body = response.json()
    scopes_header = response.headers.get("x-oauth-scopes", "")
    scopes = tuple(s.strip() for s in scopes_header.split(",") if s.strip())
    return GitHubIdentity(
        login=str(body["login"]),
        name=body.get("name"),
        scopes=scopes,
        rate_limit_remaining=client.rate_limit_remaining,
    )


def save_token(token: str, login: str) -> Path:
    """Write the token to the credentials file, readable only by this user.

    Written to a temporary file and then renamed, so a crash mid-write can never
    leave a half-written credentials file behind.
    """
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    _restrict(directory, 0o700)
    path = credentials_path()
    temporary = path.with_suffix(".tmp")
    payload = {
        "github_token": token,
        "login": login,
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _restrict(temporary, 0o600)
    temporary.replace(path)
    return path


def delete_token() -> bool:
    """Remove the saved login. Returns False if there was nothing to remove."""
    path = credentials_path()
    if not path.exists():
        return False
    path.unlink()
    return True


def _restrict(path: Path, mode: int) -> None:
    """Make a file or folder private on macOS/Linux.

    On Windows `chmod` can only toggle read-only, so this is a no-op there; the
    file is still inside the user's own profile folder, which other accounts on
    the machine cannot read by default.
    """
    if os.name == "posix":
        path.chmod(mode)
