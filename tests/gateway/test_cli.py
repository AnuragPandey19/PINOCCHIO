"""The `pinocchio` command: verify end to end, clean JSON, exit codes, --user, check, login, logout."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pinocchio import cli
from pinocchio.core import pipeline as services
from pinocchio.core.errors import GitHubAuthError
from pinocchio.core.storage import StorageEngine
from pinocchio.web import auth
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes import portal
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> StorageEngine:
    st = StorageEngine(db_path=str(tmp_path / "portal.db"))
    st.initialize()
    monkeypatch.setattr(StorageEngine, "_instance", st)
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path / "data"))
    fake = shop_pull_request()
    add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
    monkeypatch.setattr(gateway_route, "make_client", fake.client)
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    monkeypatch.setattr(auth, "credentials_path", lambda: tmp_path / "home" / "credentials.json")
    monkeypatch.setattr(auth, "config_dir", lambda: tmp_path / "home")
    return st


def test_verify_json_is_clean_and_exit_code_matches(storage: StorageEngine, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["verify", PR, "--budget", "1000", "--json"])
    out, err = capsys.readouterr()
    result = json.loads(out)  # nothing but JSON on stdout
    assert "Fetching" in err and "Running" in err, "progress goes to stderr"
    assert result["status"] == "COMPLETED" and result["link"] == PR
    assert code == {"ACCEPT": 0, "REJECT": 1, "ABSTAIN": 2}[result["verdict"]]
    assert len(result["jury"]) == 5 and "advisory" in result


def test_verify_human_output(storage: StorageEngine, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["verify", PR])
    out = capsys.readouterr().out
    assert "Verdict:" in out and "advisory" in out


def test_verify_for_a_website_user(storage: StorageEngine, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["verify", PR, "--user", "nobody"]) == cli.EXIT_FAILED
    assert "No website account" in capsys.readouterr().err
    portal._ensure_tables(storage)
    with storage.connection() as conn:
        conn.execute("INSERT INTO portal_users VALUES ('anurag', '', 'x', 'y', '2026-12-10')")
    cli.main(["verify", PR, "--user", "anurag", "--json"])
    run_id = json.loads(capsys.readouterr().out)["id"]
    with storage.connection() as conn:
        assert conn.execute("SELECT username FROM portal_runs WHERE assessment_id = ?", (run_id,)).fetchone()[0] == "anurag"


def test_bad_link_exits_3(storage: StorageEngine, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["verify", "not a link"]) == cli.EXIT_FAILED
    assert "Could not start" in capsys.readouterr().err


def test_budget_choices() -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["verify", PR, "--budget", "4000"])


def test_check(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import pinocchio.core.setup_check as sc

    monkeypatch.setattr(sc, "run_checks", lambda: {"ready": False, "checks": [
        {"key": "model", "title": "Jury model", "status": "fail", "message": "not answering", "fix": "start it"}]})
    assert cli.main(["check"]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] Jury model: not answering" in out and "Fix: start it" in out


def test_login_and_logout(storage: StorageEngine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def rejects(client: object) -> None:
        raise GitHubAuthError("bad credentials")

    monkeypatch.setattr(auth, "verify_token", rejects)
    assert cli.main(["login", "--token", "ghp_wrong"]) == 1
    assert not auth.credentials_path().exists(), "nothing is saved for a rejected token"
    assert cli.main(["login", "--token", "   "]) == 1, "an empty token is a message, not a crash"
    monkeypatch.setattr(auth, "verify_token", lambda client: auth.GitHubIdentity("anurag", None, (), 4999))
    assert cli.main(["login", "--token", "ghp_secret_value"]) == 0
    out = capsys.readouterr().out
    assert "Signed in to GitHub as anurag" in out and "ghp_secret_value" not in out, "the token is never printed"
    assert cli.main(["logout"]) == 0 and not auth.credentials_path().exists()
    assert cli.main(["logout"]) == 0 and "No saved GitHub token" in capsys.readouterr().out
