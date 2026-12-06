"""Automated Test Center router for executing pytest suites in isolated subprocesses."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException

from token_optimizer.app.models import RunTestsRequest, RunTestsResponse, TestResultItem

router = APIRouter(prefix="/api/tests", tags=["Test Center"])


def is_valid_token_optimizer_tests(dir_path: Path) -> bool:
    """Verifies that a directory is genuinely the Token Optimizer test suite."""
    if not dir_path.is_dir():
        return False
    # Check for signature files in Token Optimizer test suite
    has_budget = (dir_path / "unit" / "test_budget_behavior.py").is_file() or (dir_path / "test_budget_behavior.py").is_file()
    has_parsers = (dir_path / "unit" / "test_parsers.py").is_file() or (dir_path / "test_parsers.py").is_file()
    return has_budget or has_parsers


def resolve_distribution_paths() -> tuple[Path, Path]:
    """Finds distribution root and packaged tests directory reliably across all launch scenarios:
    1. Extracted source distribution (root contains tests/ and pyproject.toml).
    2. Different current working directory (running python from arbitrary directory).
    3. Installed package (token_optimizer installed into site-packages with packaged tests).
    4. CLI invocation from any directory.
    """
    cur = Path(__file__).resolve()

    # 1. Look for root containing pyproject.toml and tests/ among parents
    for p in [cur] + list(cur.parents):
        if (p / "pyproject.toml").is_file() and is_valid_token_optimizer_tests(p / "tests"):
            return p, p / "tests"

    # 2. Check upward from token_optimizer package location
    try:
        import token_optimizer
        pkg_root = Path(token_optimizer.__file__).resolve().parent
        # If in src layout: pkg_root is .../src/token_optimizer -> parent is src -> parent is dist_root
        if pkg_root.parent.name == "src" and is_valid_token_optimizer_tests(pkg_root.parent.parent / "tests"):
            return pkg_root.parent.parent, pkg_root.parent.parent / "tests"
        # If tests/ is sibling to package (installed wheel/sdist)
        if is_valid_token_optimizer_tests(pkg_root.parent / "tests"):
            return pkg_root.parent, pkg_root.parent / "tests"
        if is_valid_token_optimizer_tests(pkg_root / "tests"):
            return pkg_root.parent, pkg_root / "tests"
    except Exception:
        pass

    # 3. Check environment variable override
    env_dir = os.environ.get("TOKEN_OPTIMIZER_TESTS_DIR")
    if env_dir:
        p_env = Path(env_dir).resolve()
        if is_valid_token_optimizer_tests(p_env):
            root = p_env.parent
            return root, p_env

    # 4. Check cwd and upward from cwd (ONLY if verified as genuine token optimizer tests!)
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        if is_valid_token_optimizer_tests(p / "tests"):
            return p, p / "tests"

    raise FileNotFoundError(
        "Could not locate packaged Token Optimizer tests directory containing test_budget_behavior.py. "
        "Tests are not available in this installation."
    )


def resolve_suite_targets(tests_dir: Path, suite_key: str) -> List[Path]:
    """Resolves specific test files or directories for the requested test suite."""
    suite_key = (suite_key or "all").lower().strip()

    if suite_key == "all":
        return [tests_dir]

    if suite_key == "unit":
        if (tests_dir / "unit").is_dir():
            return [tests_dir / "unit"]
        return [tests_dir]

    if suite_key == "integration":
        if (tests_dir / "integration").is_dir():
            return [tests_dir / "integration"]
        cand = tests_dir / "test_end_to_end_optimization.py"
        if cand.is_file():
            return [cand]
        raise HTTPException(
            status_code=404,
            detail=f"Integration test suite not found in {tests_dir}",
        )

    if suite_key == "budget":
        candidates = [
            tests_dir / "unit" / "test_budget_behavior.py",
            tests_dir / "test_budget_behavior.py",
        ]
        for c in candidates:
            if c.is_file():
                return [c]
        raise HTTPException(
            status_code=404,
            detail=f"Budget test file (test_budget_behavior.py) not found in {tests_dir}",
        )

    if suite_key == "compression":
        candidates = [
            tests_dir / "unit" / "test_compression_evaluation.py",
            tests_dir / "unit" / "test_syntax_compression.py",
            tests_dir / "test_compression_evaluation.py",
            tests_dir / "test_syntax_compression.py",
        ]
        existing = [c for c in candidates if c.is_file()]
        if existing:
            return existing
        raise HTTPException(
            status_code=404,
            detail=f"Compression test files not found in {tests_dir}",
        )

    if suite_key == "parsers":
        candidates = [
            tests_dir / "unit" / "test_parsers.py",
            tests_dir / "test_parsers.py",
        ]
        for c in candidates:
            if c.is_file():
                return [c]
        raise HTTPException(
            status_code=404,
            detail=f"Parsers test file (test_parsers.py) not found in {tests_dir}",
        )

    if suite_key == "cli":
        candidates = [
            tests_dir / "unit" / "test_cli.py",
            tests_dir / "test_cli.py",
        ]
        for c in candidates:
            if c.is_file():
                return [c]
        raise HTTPException(
            status_code=404,
            detail=f"CLI test file (test_cli.py) not found in {tests_dir}",
        )

    custom_target = tests_dir / suite_key
    if custom_target.exists():
        return [custom_target]

    raise HTTPException(
        status_code=400,
        detail=f"Unknown test suite '{suite_key}'. Available: all, unit, integration, budget, compression, parsers, cli.",
    )


@router.post("/run", response_model=RunTestsResponse)
def execute_test_suite(req: RunTestsRequest) -> RunTestsResponse:
    """Executes the test suite in an isolated subprocess with controlled environment and timeouts."""
    try:
        pkg_root, tests_dir = resolve_distribution_paths()
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))

    # Verify pytest is available
    try:
        import pytest  # noqa: F401
    except ImportError:
        raise HTTPException(
            status_code=500,
            detail="pytest is not installed in the current Python environment.",
        )

    suite_key = (req.suite or "all").lower().strip()
    target_paths = resolve_suite_targets(tests_dir, suite_key)

    for target in target_paths:
        if not target.exists():
            raise HTTPException(
                status_code=404,
                detail=f"Test path does not exist for suite '{suite_key}': {target}",
            )

    cmd = [
        sys.executable,
        "-m",
        "pytest",
    ]
    for target in target_paths:
        cmd.append(str(target))

    # Determine pythonpath to inject into pytest subprocess
    pythonpaths = []
    if (pkg_root / "src" / "token_optimizer").is_dir():
        pythonpaths.append(str(pkg_root / "src"))
    elif (pkg_root / "token_optimizer").is_dir():
        pythonpaths.append(str(pkg_root))
    else:
        try:
            import token_optimizer
            pythonpaths.append(str(Path(token_optimizer.__file__).resolve().parent.parent))
        except Exception:
            pythonpaths.append(str(pkg_root))

    cmd.extend([
        "-v",
        "--strict-markers",
        "-o",
        f"pythonpath={os.pathsep.join(pythonpaths)}",
    ])

    sub_env = os.environ.copy()
    existing_pp = sub_env.get("PYTHONPATH", "")
    sub_env["PYTHONPATH"] = os.pathsep.join(pythonpaths + ([existing_pp] if existing_pp else []))

    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, cwd=pkg_root, env=sub_env, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Test suite execution timed out (exceeded 120s).")
    duration = time.perf_counter() - t0

    stdout = p.stdout or ""
    stderr = p.stderr or ""

    # Parse pytest output
    items: List[TestResultItem] = []
    collected = 0
    passed = 0
    failed = 0
    skipped = 0
    deselected = 0

    col_match = re.search(r"collected (\d+) items", stdout)
    if col_match:
        collected = int(col_match.group(1))

    for line in stdout.splitlines():
        # Match lines like: tests/unit/test_parsers.py::test_python_ast_parsing PASSED [ 63%]
        m = re.match(r"([^\s]+::([^\s]+))\s+(PASSED|FAILED|SKIPPED|ERROR)", line)
        if m:
            test_id, name, status = m.groups()
            parts = test_id.replace("\\", "/").split("/")
            suite_name = parts[1] if len(parts) > 1 else suite_key
            items.append(
                TestResultItem(
                    test_id=test_id,
                    name=name,
                    suite=suite_name,
                    status=status,
                    duration_s=round(duration / max(1, collected), 3),
                )
            )
            if status == "PASSED":
                passed += 1
            elif status == "FAILED":
                failed += 1
            elif status == "SKIPPED":
                skipped += 1

    # In case pattern matching missed summary numbers
    sum_match = re.search(r"(=+)\s+(?:(\d+) passed)?(?:, )?(?:(\d+) failed)?(?:, )?(?:(\d+) skipped)?(?:, )?(?:(\d+) deselected)?.*in ([\d\.]+)s", stdout)
    if sum_match:
        if sum_match.group(2):
            passed = int(sum_match.group(2))
        if sum_match.group(3):
            failed = int(sum_match.group(3))
        if sum_match.group(4):
            skipped = int(sum_match.group(4))
        if sum_match.group(5):
            deselected = int(sum_match.group(5))

    total_collected = collected or len(items)
    # Never report zero collected tests as a successful test run
    is_success = (p.returncode == 0) and (total_collected > 0) and (failed == 0)

    if total_collected == 0:
        is_success = False
        if not stderr:
            stderr = f"Warning: pytest collected 0 tests for suite '{suite_key}'."

    return RunTestsResponse(
        timestamp=time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        total_collected=total_collected,
        passed=passed,
        failed=failed,
        skipped=skipped,
        deselected=deselected,
        duration_seconds=round(duration, 2),
        tests=items,
        stdout=stdout,
        stderr=stderr,
        command=" ".join(cmd),
        all_passed=is_success,
    )
