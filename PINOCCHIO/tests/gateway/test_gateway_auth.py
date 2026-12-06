"""Login: where the token comes from, where it is kept, and that it stays secret."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import httpx
import pytest

from pinocchio.common.errors import GatewayError, GitHubAuthError
from pinocchio.gateway import auth
from pinocchio.gateway.client import GitHubClient


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Never read or write the real ~/.pinocchio, and ignore the developer's own env vars."""
    monkeypatch.setenv(auth.HOME_ENV, str(tmp_path / "home"))
    for var in auth.ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    return tmp_path / "home"


def test_nothing_configured_means_anonymous() -> None:
    assert auth.resolve_token() is None


def test_saved_token_round_trip(isolated_home: Path) -> None:
    path = auth.save_token("ghp_secret1234", "anurag")
    assert path == isolated_home / "credentials.json"
    found = auth.resolve_token()
    assert found is not None
    assert found.token == "ghp_secret1234"
    assert "saved login" in found.origin


@pytest.mark.skipif(os.name != "posix", reason="file permissions are POSIX-only")
def test_saved_token_is_private_to_the_user() -> None:
    path = auth.save_token("ghp_secret1234", "anurag")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_environment_variable_wins_over_saved_login(monkeypatch: pytest.MonkeyPatch) -> None:
    auth.save_token("ghp_saved", "anurag")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_from_env")
    found = auth.resolve_token()
    assert found is not None
    assert found.token == "ghp_from_env"
    assert "GITHUB_TOKEN" in found.origin


def test_pinocchio_variable_wins_over_github_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_generic")
    monkeypatch.setenv("PINOCCHIO_GITHUB_TOKEN", "ghp_specific")
    found = auth.resolve_token()
    assert found is not None
    assert found.token == "ghp_specific"


def test_corrupt_credentials_file_is_a_clear_error(isolated_home: Path) -> None:
    isolated_home.mkdir(parents=True)
    (isolated_home / "credentials.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(GatewayError, match="pinocchio logout"):
        auth.resolve_token()


def test_logout() -> None:
    auth.save_token("ghp_x12345678", "anurag")
    assert auth.delete_token() is True
    assert auth.delete_token() is False
    assert auth.resolve_token() is None


@pytest.mark.parametrize(
    ("token", "masked"),
    [
        ("ghp_abcdefgh12345678", "ghp_…5678"),
        ("github_pat_11AAAA9999", "github_…9999"),
        ("short", "…"),
    ],
)
def test_mask_never_shows_the_whole_token(token: str, masked: str) -> None:
    assert auth.mask(token) == masked


def test_clean_token_strips_paste_whitespace_and_rejects_junk() -> None:
    assert auth.clean_token("  ghp_abc\n") == "ghp_abc"
    with pytest.raises(GatewayError):
        auth.clean_token("   ")
    with pytest.raises(GatewayError, match="spaces"):
        auth.clean_token("ghp_abc def")


def _github(status: int, body: dict[str, object], headers: dict[str, str]) -> GitHubClient:
    transport = httpx.MockTransport(lambda _r: httpx.Response(status, json=body, headers=headers))
    return GitHubClient("ghp_x", transport=transport, sleep=lambda _s: None)


def test_verify_token_reads_identity_and_scopes() -> None:
    headers = {"x-oauth-scopes": "repo, read:org", "x-ratelimit-remaining": "4999"}
    identity = auth.verify_token(_github(200, {"login": "anurag", "name": "Anurag"}, headers))
    assert identity.login == "anurag"
    assert identity.scopes == ("repo", "read:org")
    assert identity.rate_limit_remaining == 4999


def test_verify_token_rejects_a_bad_token() -> None:
    with pytest.raises(GitHubAuthError):
        auth.verify_token(_github(401, {"message": "Bad credentials"}, {}))


def test_credentials_file_holds_only_what_it_should(isolated_home: Path) -> None:
    auth.save_token("ghp_secret1234", "anurag")
    data = json.loads((isolated_home / "credentials.json").read_text(encoding="utf-8"))
    assert set(data) == {"github_token", "login", "saved_at"}
