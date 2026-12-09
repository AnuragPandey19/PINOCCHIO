"""Retrieval models load from the local cache first and go online only if that fails."""

from __future__ import annotations

from pinocchio.retrieve.hf_local import load_local_first


def test_uses_the_local_copy_when_there_is_one() -> None:
    calls = []

    def factory(name, **kw):  # noqa: ANN001, ANN003
        calls.append(kw)
        return "model"

    assert load_local_first(factory, "m", device="cpu") == "model"
    assert calls == [{"local_files_only": True, "device": "cpu"}]


def test_goes_online_when_not_cached() -> None:
    calls = []

    def factory(name, **kw):  # noqa: ANN001, ANN003
        calls.append(kw)
        if kw.get("local_files_only"):
            raise OSError("not in cache")
        return "downloaded"

    assert load_local_first(factory, "m") == "downloaded"
    assert calls == [{"local_files_only": True}, {}]


def test_older_library_without_the_argument() -> None:
    def factory(name, device="cpu"):  # noqa: ANN001
        return "old"

    assert load_local_first(factory, "m", device="cpu") == "old"
