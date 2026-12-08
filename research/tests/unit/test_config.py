"""Tests for configuration.

`Rules.md` R5.4 puts every tunable value here, and `Architecture.md` P4 requires
every result to trace back to one. A setting that silently accepts a bad value
would produce a run record that lies about what was run.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from pinocchio_research.legacy.config import Settings, find_project_root


class TestDefaults:
    def test_declared_tokenizer_is_the_recorded_decision(self) -> None:
        """Memory.md D3 — cl100k_base until the model is chosen in Phase 4."""
        assert Settings().tokenizer == "cl100k_base"

    def test_seed_is_fixed(self) -> None:
        """R3.4 — the value is arbitrary; that it is fixed and recorded is not."""
        assert isinstance(Settings().seed, int)

    def test_verification_defaults_exist(self) -> None:
        settings = Settings()
        assert settings.default_budget > 0
        assert settings.max_steps > 0


class TestOverrides:
    def test_constructor_arguments_win(self) -> None:
        assert Settings(tokenizer="o200k_base").tokenizer == "o200k_base"

    def test_environment_variables_are_read_with_the_prefix(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PINOCCHIO_DEFAULT_BUDGET", "8000")
        assert Settings().default_budget == 8000

    def test_unknown_setting_is_rejected(self) -> None:
        """`extra="forbid"` so a typo fails loudly instead of being ignored (R4.1)."""
        with pytest.raises(ValidationError):
            Settings(tokeniser="cl100k_base")  # type: ignore[call-arg]

    def test_settings_are_frozen(self) -> None:
        """R5.6 — configuration is passed in, never mutated in place."""
        settings = Settings()
        with pytest.raises(ValidationError):
            settings.seed = 1


class TestValidation:
    @pytest.mark.parametrize("value", [0, -1])
    def test_non_positive_budget_is_rejected(self, value: int) -> None:
        with pytest.raises(ValidationError):
            Settings(default_budget=value)

    @pytest.mark.parametrize("value", [0, -5])
    def test_non_positive_max_steps_is_rejected(self, value: int) -> None:
        with pytest.raises(ValidationError):
            Settings(max_steps=value)

    def test_negative_seed_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Settings(seed=-1)

    def test_log_level_is_normalised(self) -> None:
        assert Settings(log_level="debug").log_level == "DEBUG"

    def test_unknown_log_level_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Settings(log_level="chatty")


class TestPaths:
    def test_project_root_is_the_directory_holding_pyproject(self) -> None:
        root = find_project_root()
        assert (root / "pyproject.toml").is_file()

    def test_relative_paths_resolve_against_the_project_root(self) -> None:
        settings = Settings()
        assert settings.cache_path == settings.project_root / "data/cache"
        assert settings.runs_path == settings.project_root / "experiments/runs"

    def test_absolute_paths_are_left_alone(self, tmp_path: Path) -> None:
        settings = Settings(cache_dir=tmp_path)
        assert settings.cache_path == tmp_path

    def test_falls_back_to_cwd_when_no_marker_is_found(self, tmp_path: Path) -> None:
        assert find_project_root(tmp_path / "nowhere") == Path.cwd()
