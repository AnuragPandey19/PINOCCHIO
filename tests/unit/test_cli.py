"""Tests for the command line.

`Phases.md` Phase 0 exit criterion: *"`pinocchio --version` prints a version."*
"""

from __future__ import annotations

from typer.testing import CliRunner

from pinocchio import __version__
from pinocchio.cli.main import app

runner = CliRunner()


def test_version_flag_prints_the_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_short_version_flag_works() -> None:
    result = runner.invoke(app, ["-V"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_bare_invocation_shows_help_rather_than_failing_silently() -> None:
    result = runner.invoke(app, [])
    assert "Budget-aware verification" in result.stdout


def test_no_commands_are_registered_yet() -> None:
    """Phase 0 ships the app and --version only.

    Pinned deliberately: `Rules.md` R1.1 forbids building a later phase's feature,
    and a command that prints "not implemented" is still that command existing.
    This test fails the moment someone adds one early, which is the point.
    """
    assert app.registered_commands == []
