"""Local lightweight JSON storage for experiment history, custom cases, and benchmarks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

PKG_ROOT = Path(__file__).resolve().parent.parent.parent.parent
STORAGE_DIR = PKG_ROOT / "results"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

HISTORY_FILE = STORAGE_DIR / "experiment_history.json"
CUSTOM_CASES_FILE = STORAGE_DIR / "custom_test_cases.json"
BENCHMARK_HISTORY_FILE = STORAGE_DIR / "benchmark_history.json"


def _read_json_list(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_json_list(path: Path, data: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# 1. Experiment History
def get_experiment_history() -> List[Dict[str, Any]]:
    return _read_json_list(HISTORY_FILE)


def add_experiment_record(record: Dict[str, Any]) -> None:
    history = _read_json_list(HISTORY_FILE)
    # Sanitize: exclude full source code of all chunks if too large
    history.insert(0, record)
    # Keep last 100 experiments
    history = history[:100]
    _write_json_list(HISTORY_FILE, history)


def clear_experiment_history() -> None:
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()


def get_experiment_by_id(exp_id: str) -> Optional[Dict[str, Any]]:
    for rec in get_experiment_history():
        if rec.get("experiment_id") == exp_id:
            return rec
    return None


# 2. Custom Test Cases
def get_custom_test_cases() -> List[Dict[str, Any]]:
    return _read_json_list(CUSTOM_CASES_FILE)


def save_custom_test_case(case_data: Dict[str, Any]) -> None:
    cases = get_custom_test_cases()
    # Check if updating existing
    updated = False
    for idx, c in enumerate(cases):
        if c.get("case_id") == case_data.get("case_id"):
            cases[idx] = case_data
            updated = True
            break
    if not updated:
        cases.insert(0, case_data)
    _write_json_list(CUSTOM_CASES_FILE, cases)


def delete_custom_test_case(case_id: str) -> bool:
    cases = get_custom_test_cases()
    filtered = [c for c in cases if c.get("case_id") != case_id]
    if len(filtered) != len(cases):
        _write_json_list(CUSTOM_CASES_FILE, filtered)
        return True
    return False


# 3. Benchmark History
def get_benchmark_history() -> List[Dict[str, Any]]:
    return _read_json_list(BENCHMARK_HISTORY_FILE)


def add_benchmark_record(record: Dict[str, Any]) -> None:
    history = get_benchmark_history()
    history.insert(0, record)
    history = history[:50]
    _write_json_list(BENCHMARK_HISTORY_FILE, history)
