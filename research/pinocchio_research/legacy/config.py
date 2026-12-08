"""All configuration, in one place.

Owner: Anurag (`common/` and `config.py`).

Why this module exists: `Rules.md` R5.4 — budgets, thresholds, k values, step
limits and model names never appear as literals in logic. A number in the middle
of a function is a number nobody can find when a reviewer asks what it was set to,
and `Architecture.md` P4 requires every result to trace back to a configuration.

Also R5.6 — no global mutable state. There is no module-level `settings` object
here. `Settings` is constructed at the boundary (the CLI) and passed down. If you
find yourself wanting to import a singleton from this module, pass the object in
instead.

Configuration precedence, highest first: explicit constructor arguments, then
environment variables prefixed `PINOCCHIO_`, then `.env`, then the defaults below.

Hashing this configuration into a `config_hash` is `evaluation/runrecord.py`
(Phase 3, Pankaj). It is deliberately not done here — Phase 0 owns the values, not
the run record.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_MARKER = "pyproject.toml"


def find_project_root(start: Path | None = None) -> Path:
    """Locate the project root by walking up to the directory holding pyproject.toml.

    Needed because the default data and experiment paths are relative to the
    project, not to whatever directory a command happens to be run from. Falls
    back to the current working directory rather than raising, so that an
    installed (non-editable) copy still works.
    """
    here = (start or Path(__file__)).resolve()
    for candidate in (here, *here.parents):
        if (candidate / _ROOT_MARKER).is_file():
            return candidate
    return Path.cwd()


class Settings(BaseSettings):
    """Every tunable value in PINOCCHIO."""

    model_config = SettingsConfigDict(
        env_prefix="PINOCCHIO_",
        env_file=".env",
        env_file_encoding="utf-8",
        dotenv_filtering="only_existing",
        extra="forbid",
        frozen=True,
    )

    # --- paths ---------------------------------------------------------------
    project_root: Path = Field(default_factory=find_project_root)
    data_dir: Path = Path("data")
    cache_dir: Path = Path("data/cache")
    runs_dir: Path = Path("experiments/runs")
    results_dir: Path = Path("experiments/results")
    figures_dir: Path = Path("experiments/figures")

    # --- token accounting ----------------------------------------------------
    tokenizer: str = "cl100k_base"
    """Name of the tokenizer every reported cost is measured in (`Memory.md` D3).

    Recorded on every `Chunk` and in the config hash. Changing this makes previously
    measured counts incomparable and requires a re-index — which is exactly why it
    is a declared setting rather than a default buried in `tokens.py`.
    """

    # --- reproducibility -----------------------------------------------------
    seed: int = 20260905
    """Seed for every stochastic component (`Rules.md` R3.4).

    The specific value is arbitrary. That it is fixed, and recorded in the run
    record, is not.
    """

    # --- verification defaults -----------------------------------------------
    default_budget: int = 4000
    """Tokens allowed per instance when no budget is given. One of the sweep points
    in `PRD.md` F9, chosen so the default matches a measured configuration."""

    max_steps: int = 10
    """Hard ceiling on agent loop iterations (`Architecture.md` §6.4). A second,
    independent termination guarantee alongside the budget, so that a zero-cost
    tool cannot produce an infinite loop."""

    # --- logging -------------------------------------------------------------
    log_level: str = "INFO"

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}, got {value!r}")
        return upper

    @field_validator("default_budget", "max_steps")
    @classmethod
    def _validate_positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError(f"must be > 0, got {value}")
        return value

    @field_validator("seed")
    @classmethod
    def _validate_seed(cls, value: int) -> int:
        if value < 0:
            raise ValueError(f"seed must be >= 0, got {value}")
        return value

    # --- resolved paths ------------------------------------------------------
    # Relative paths above are resolved against the project root here, so that a
    # command run from a subdirectory writes to the same place as one run from the
    # root. Callers use these, not the raw fields.

    def _resolve(self, path: Path) -> Path:
        return path if path.is_absolute() else self.project_root / path

    @property
    def data_path(self) -> Path:
        return self._resolve(self.data_dir)

    @property
    def cache_path(self) -> Path:
        return self._resolve(self.cache_dir)

    @property
    def runs_path(self) -> Path:
        return self._resolve(self.runs_dir)

    @property
    def results_path(self) -> Path:
        return self._resolve(self.results_dir)

    @property
    def figures_path(self) -> Path:
        return self._resolve(self.figures_dir)
