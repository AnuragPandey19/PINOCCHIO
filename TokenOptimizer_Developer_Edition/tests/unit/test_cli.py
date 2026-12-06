"""Unit tests for Token Optimizer CLI commands."""

import argparse
from pathlib import Path
import pytest
from token_optimizer.cli import (
    cmd_benchmark,
    cmd_doctor,
    cmd_optimize,
    cmd_report,
    cmd_test,
    cmd_version,
)


class TestCLI:
    """Verifies CLI subcommands execution and return codes."""

    def test_cli_version(self, capsys):
        args = argparse.Namespace()
        code = cmd_version(args)
        captured = capsys.readouterr()
        assert code == 0
        assert "token-optimizer version" in captured.out
        assert "1.1.0" in captured.out

    def test_cli_doctor(self, capsys):
        args = argparse.Namespace()
        code = cmd_doctor(args)
        captured = capsys.readouterr()
        assert code in (0, 1)
        assert "Doctor diagnostics" in captured.out
        assert "TokenOptimizer Facade Initialization" in captured.out

    def test_cli_optimize_basic(self, tmp_path, capsys):
        sample = tmp_path / "sample.py"
        sample.write_text("def foo():\n    return 42\n", encoding="utf-8")
        out_json = tmp_path / "out.json"

        args = argparse.Namespace(
            input=str(sample),
            budget=200,
            config="CONFIG_C",
            diff="",
            language="python",
            output=str(out_json),
        )
        code = cmd_optimize(args)
        captured = capsys.readouterr()
        assert code in (0, 2)
        assert out_json.exists()
        assert "TOKEN OPTIMIZATION RESULTS" in captured.out

    def test_cli_optimize_invalid_path(self, capsys):
        args = argparse.Namespace(
            input="non_existent_file_xyz_123.py",
            budget=200,
            config="CONFIG_C",
            diff="",
            language=None,
            output=None,
        )
        code = cmd_optimize(args)
        assert code == 1

    def test_cli_report(self, tmp_path, capsys):
        res_file = tmp_path / "res.json"
        res_file.write_text('{"status": "SUCCESS_WITHIN_BUDGET", "retained_tokens": 50}', encoding="utf-8")

        args = argparse.Namespace(
            input=str(res_file),
            format="markdown",
            output=None,
        )
        code = cmd_report(args)
        captured = capsys.readouterr()
        assert code == 0
        assert "# Token Optimizer Experiment Report" in captured.out

    def test_cli_test_suite_parsers(self, capsys):
        """Verifies CLI test command executes a specific suite."""
        args = argparse.Namespace(
            suite="parsers",
            verbose=False,
        )
        code = cmd_test(args)
        captured = capsys.readouterr()
        assert code == 0
        assert "Executing automated test suite" in captured.out
        assert "Test run completed in" in captured.out

    def test_cli_benchmark(self, capsys):
        """Verifies CLI benchmark command runs synthetic comparisons."""
        args = argparse.Namespace(
            budgets="100,200",
            output=None,
        )
        code = cmd_benchmark(args)
        captured = capsys.readouterr()
        assert code == 0
        assert "Running Token Optimizer benchmarks" in captured.out
        assert "optimality_ratio" in captured.out
