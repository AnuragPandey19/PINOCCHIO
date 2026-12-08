"""Where the app keeps its data: one setting, honoured everywhere, never the real folder in tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from pinocchio.core.paths import DATA_DIR_ENV, PROJECT_ROOT, data_dir
from pinocchio.core.storage import StorageEngine


def test_default_is_the_project_data_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(DATA_DIR_ENV, raising=False)
    assert data_dir() == PROJECT_ROOT / "data"


def test_relative_setting_is_taken_from_the_project_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, "my_data")
    assert data_dir() == PROJECT_ROOT / "my_data"


def test_absolute_setting_is_used_as_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    assert data_dir() == tmp_path


def test_setting_is_read_when_asked_not_at_import(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # A value loaded from .env after the app started must still count.
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "first"))
    first = data_dir()
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "second"))
    assert data_dir() != first


def test_database_goes_into_the_data_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    assert StorageEngine().db_path == tmp_path / "pinocchio_app.db"


def test_the_test_run_never_uses_the_real_data_folder() -> None:
    # conftest.py points the whole run at a temporary folder.
    assert data_dir() != PROJECT_ROOT / "data"
    assert data_dir().resolve() != (PROJECT_ROOT / "data").resolve()


def test_embedding_cache_lives_in_the_data_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # It used to be "data/cache/embeddings" relative to wherever the program was started from.
    from pinocchio.retrieve.dense import DenseRetriever

    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    assert DenseRetriever(chunks=[]).cache_dir == tmp_path / "cache" / "embeddings"
