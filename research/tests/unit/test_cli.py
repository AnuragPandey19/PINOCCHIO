"""Tests for the command line.

`Phases.md` Phase 0 exit criterion: *"`pinocchio --version` prints a version."*
"""

from __future__ import annotations

from typer.testing import CliRunner

from pinocchio import __version__
from pinocchio_research.cli.main import app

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


def test_prepare_command_is_registered() -> None:
    """Steps 1–3 register the `prepare` command."""
    cmd_names = [c.name for c in app.registered_commands]
    assert "prepare" in cmd_names


def test_prepare_help_displays_hybrid_options() -> None:
    """Verify that `pinocchio prepare --help` exposes all hybrid and manual flags."""
    result = runner.invoke(app, ["prepare", "--help"])
    assert result.exit_code == 0
    assert "--patch" in result.stdout
    assert "--repo" in result.stdout
    assert "--pr" in result.stdout
    assert "--bug-report" in result.stdout
    assert "--tests" in result.stdout
    assert "--ci" in result.stdout
    assert "--history" in result.stdout
