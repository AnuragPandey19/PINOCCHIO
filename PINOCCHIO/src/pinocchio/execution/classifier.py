"""Log and execution classifier for Phase 3 CI Execution Adapter.

Parses command exit codes, execution signals, and raw test logs to classify
the execution outcome into:
PASS, TEST_FAILURE, BUILD_FAILURE, TIMEOUT, INFRA_FAILURE, DEPENDENCY_FAILURE, UNKNOWN.
"""

from __future__ import annotations

import re

from pinocchio.execution.models import (
    CIExecutionOutcome,
    CIRunReport,
    TestResultRecord,
)

# Regex patterns for infrastructure faults (OOM, disk full, runner crash, segfault)
INFRA_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"out of memory", re.IGNORECASE),
    re.compile(r"oom-killer|oomkilled", re.IGNORECASE),
    re.compile(r"no space left on device", re.IGNORECASE),
    re.compile(r"cannot connect to the docker daemon", re.IGNORECASE),
    re.compile(r"runner.*lost communication", re.IGNORECASE),
    re.compile(r"segmentation fault|sigsegv", re.IGNORECASE),
    re.compile(r"killed\s+process\s+\d+", re.IGNORECASE),
]

# Regex patterns for package/dependency resolution failures
DEPENDENCY_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"no matching distribution found for", re.IGNORECASE),
    re.compile(r"could not find a version that satisfies the requirement", re.IGNORECASE),
    re.compile(r"resolutionimpossible", re.IGNORECASE),
    re.compile(r"npm ERR! code (?:ENOTFOUND|E404|ETARGET|ERESOLVE)", re.IGNORECASE),
    re.compile(r"pip._vendor.urllib3.exceptions", re.IGNORECASE),
    re.compile(r"could not resolve dependencies", re.IGNORECASE),
    re.compile(r"failed to fetch.*(?:deb|rpm|pypi|npmjs)", re.IGNORECASE),
    re.compile(r"connection reset by peer.*(?:pypi|github|rubygems)", re.IGNORECASE),
]

# Regex patterns for syntax or build/compilation errors
BUILD_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"syntaxerror:", re.IGNORECASE),
    re.compile(r"indentationerror:", re.IGNORECASE),
    re.compile(r"taberror:", re.IGNORECASE),
    re.compile(r"build failed.*compilation error", re.IGNORECASE),
    re.compile(r"cannot find symbol", re.IGNORECASE),
    re.compile(r"fatal error: .*?: no such file or directory", re.IGNORECASE),
    re.compile(r"npm ERR! code ELIFECYCLE", re.IGNORECASE),
]

# Regex patterns for test failures across pytest, unittest, maven/junit, jest
TEST_FAIL_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"={3,}\s*FAILURES\s*={3,}", re.IGNORECASE),
    re.compile(r"FAILED\s+[\w/\.\-]+::\w+", re.IGNORECASE),
    re.compile(r"FAIL:\s+\w+\s+\([\w\.]+\)", re.IGNORECASE),
    re.compile(r"FAILED\s+\(failures=\d+", re.IGNORECASE),
    re.compile(r"FAILED\s+\(errors=\d+", re.IGNORECASE),
    re.compile(r"Tests run: \d+, Failures: [1-9]\d*", re.IGNORECASE),
    re.compile(r"Tests run: \d+, Failures: 0, Errors: [1-9]\d*", re.IGNORECASE),
    re.compile(r"FAIL\s+[\w/\.\-]+\.[jt]sx?", re.IGNORECASE),
]

# Specific failure extractor for pytest style: FAILED test_path.py::test_func - message
PYTEST_FAIL_EXTRACTOR = re.compile(
    r"^FAILED\s+([^\s:]+::[^\s]+)(?:\s+-\s+(.+))?$",
    re.MULTILINE,
)

# Specific failure extractor for unittest style: FAIL: test_name (__main__.TestClass)
UNITTEST_FAIL_EXTRACTOR = re.compile(
    r"^(?:FAIL|ERROR):\s+([^\s]+)\s+\(([^)]+)\)",
    re.MULTILINE,
)


def classify_execution(
    logs: str,
    exit_code: int | None = None,
    timed_out: bool = False,
    duration_s: float = 0.0,
    run_id: str = "ci-run",
) -> CIRunReport:
    """Analyze execution logs, exit codes, and timing to produce a CIRunReport."""
    diagnostics: list[str] = []

    # 1. Check for Timeout
    is_timeout = (
        timed_out or (exit_code == 124) or "pytest-timeout" in logs or "Command timed out" in logs
    )
    if is_timeout:
        diagnostics.append("Execution exceeded wall-clock timeout limit.")
        return CIRunReport(
            run_id=run_id,
            outcome=CIExecutionOutcome.TIMEOUT,
            exit_code=exit_code,
            duration_s=duration_s,
            raw_logs=logs,
            diagnostic_messages=diagnostics,
        )

    # 2. Check for Infrastructure Failures (OOM, killed process, runner crash)
    # Exit codes 137 (SIGKILL/OOM), 139 (SIGSEGV)
    if exit_code in {137, 139}:
        diagnostics.append(
            f"Infrastructure failure: process terminated by OS signal (exit code {exit_code})."
        )
        return CIRunReport(
            run_id=run_id,
            outcome=CIExecutionOutcome.INFRA_FAILURE,
            exit_code=exit_code,
            duration_s=duration_s,
            raw_logs=logs,
            diagnostic_messages=diagnostics,
        )

    for pat in INFRA_PATTERNS:
        match = pat.search(logs)
        if match:
            diagnostics.append(f"Infrastructure failure detected: '{match.group(0)}'.")
            return CIRunReport(
                run_id=run_id,
                outcome=CIExecutionOutcome.INFRA_FAILURE,
                exit_code=exit_code,
                duration_s=duration_s,
                raw_logs=logs,
                diagnostic_messages=diagnostics,
            )

    # 3. Check for Dependency / Package Resolution Failures
    for pat in DEPENDENCY_PATTERNS:
        match = pat.search(logs)
        if match:
            diagnostics.append(f"Dependency resolution failure detected: '{match.group(0)}'.")
            return CIRunReport(
                run_id=run_id,
                outcome=CIExecutionOutcome.DEPENDENCY_FAILURE,
                exit_code=exit_code,
                duration_s=duration_s,
                raw_logs=logs,
                diagnostic_messages=diagnostics,
            )

    # 4. Check for Build / Syntax Failures
    for pat in BUILD_PATTERNS:
        match = pat.search(logs)
        if match:
            diagnostics.append(f"Build or syntax error detected: '{match.group(0)}'.")
            return CIRunReport(
                run_id=run_id,
                outcome=CIExecutionOutcome.BUILD_FAILURE,
                exit_code=exit_code,
                duration_s=duration_s,
                raw_logs=logs,
                diagnostic_messages=diagnostics,
            )

    # 5. Extract Individual Test Failures
    failing_records: list[TestResultRecord] = []

    # Try Pytest format
    for m in PYTEST_FAIL_EXTRACTOR.finditer(logs):
        test_id = m.group(1).strip()
        msg = m.group(2).strip() if m.group(2) else None
        failing_records.append(
            TestResultRecord(
                test_id=test_id,
                outcome="failed",
                failure_message=msg,
                source_file=test_id.split("::")[0],
            )
        )

    # Try Unittest format
    for m in UNITTEST_FAIL_EXTRACTOR.finditer(logs):
        test_func = m.group(1).strip()
        test_cls = m.group(2).strip()
        test_id = f"{test_cls}::{test_func}"
        failing_records.append(
            TestResultRecord(
                test_id=test_id,
                outcome="failed",
                failure_message=None,
                source_file=test_cls,
            )
        )

    # 6. Check for Test Failures
    has_test_failures = bool(failing_records)
    if not has_test_failures:
        for pat in TEST_FAIL_PATTERNS:
            if pat.search(logs):
                has_test_failures = True
                break

    if has_test_failures or (exit_code == 1 and ("test" in logs.lower() or "fail" in logs.lower())):
        diagnostics.append(f"Test suite failures encountered ({len(failing_records)} parsed).")
        return CIRunReport(
            run_id=run_id,
            outcome=CIExecutionOutcome.TEST_FAILURE,
            exit_code=exit_code,
            duration_s=duration_s,
            tests_failed=len(failing_records),
            failing_tests=failing_records,
            raw_logs=logs,
            diagnostic_messages=diagnostics,
        )

    # 7. Check for Clean PASS
    # Exit code 0 or explicit passing summary
    if exit_code == 0:
        diagnostics.append("Execution completed cleanly with exit code 0.")
        return CIRunReport(
            run_id=run_id,
            outcome=CIExecutionOutcome.PASS,
            exit_code=exit_code,
            duration_s=duration_s,
            raw_logs=logs,
            diagnostic_messages=diagnostics,
        )

    # 8. Unclassified non-zero exit code
    diagnostics.append(f"Unclassified execution failure with exit code {exit_code}.")
    return CIRunReport(
        run_id=run_id,
        outcome=CIExecutionOutcome.UNKNOWN,
        exit_code=exit_code,
        duration_s=duration_s,
        raw_logs=logs,
        diagnostic_messages=diagnostics,
    )
