"""CI Execution Adapter for Phase 3.

Coordinates CI log parsing, outcome classification, and differential failure
attribution between repository baseline and candidate patches.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from pinocchio_research.execution.attribution import attribute_execution_failure
from pinocchio_research.execution.classifier import classify_execution
from pinocchio_research.execution.models import AttributedExecutionEvidence, CIRunReport


class CIExecutionAdapter:
    """Orchestrates test execution and failure attribution for candidate patches."""

    def __init__(self, default_timeout_s: float = 300.0) -> None:
        self.default_timeout_s = default_timeout_s

    def evaluate_ci_logs(
        self,
        candidate_logs: str,
        candidate_exit_code: int | None = None,
        baseline_logs: str | None = None,
        baseline_exit_code: int | None = None,
        changed_files: list[str] | None = None,
        patch_diff: str | None = None,
        timed_out: bool = False,
    ) -> AttributedExecutionEvidence:
        """Parse raw logs and produce structured attributed execution evidence."""
        cand_report = classify_execution(
            logs=candidate_logs,
            exit_code=candidate_exit_code,
            timed_out=timed_out,
            run_id="candidate-ci",
        )

        base_report: CIRunReport | None = None
        if baseline_logs is not None:
            base_report = classify_execution(
                logs=baseline_logs,
                exit_code=baseline_exit_code,
                run_id="baseline-ci",
            )

        return attribute_execution_failure(
            candidate_report=cand_report,
            baseline_report=base_report,
            changed_files=changed_files,
            patch_diff=patch_diff,
        )

    def run_command(
        self,
        cmd: list[str],
        cwd: Path | str,
        timeout_s: float | None = None,
        run_id: str = "local-exec",
    ) -> CIRunReport:
        """Execute a local shell command with strict timeout and capture logs."""
        t_limit = timeout_s if timeout_s is not None else self.default_timeout_s
        start_time = time.monotonic()
        work_dir = Path(cwd)

        try:
            res = subprocess.run(
                cmd,
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=t_limit,
                check=False,
            )
            elapsed = time.monotonic() - start_time
            combined_logs = f"{res.stdout}\n{res.stderr}".strip()
            return classify_execution(
                logs=combined_logs,
                exit_code=res.returncode,
                timed_out=False,
                duration_s=round(elapsed, 3),
                run_id=run_id,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = time.monotonic() - start_time
            out = exc.stdout or ""
            err = exc.stderr or ""
            if isinstance(out, bytes):
                out = out.decode("utf-8", errors="replace")
            if isinstance(err, bytes):
                err = err.decode("utf-8", errors="replace")
            combined_logs = f"{out}\n{err}\n[TIMEOUT] Command exceeded {t_limit}s".strip()
            return classify_execution(
                logs=combined_logs,
                exit_code=124,
                timed_out=True,
                duration_s=round(elapsed, 3),
                run_id=run_id,
            )
        except Exception as e:
            elapsed = time.monotonic() - start_time
            return classify_execution(
                logs=f"[INFRASTRUCTURE ERROR] Execution invocation failed: {e}",
                exit_code=137,
                timed_out=False,
                duration_s=round(elapsed, 3),
                run_id=run_id,
            )
