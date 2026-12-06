"""Phase 3: CI Execution Adapter and Failure Attribution.

Provides:
- Semantic classification of CI logs and exit codes
- Differential failure attribution between candidate patches and baseline runs
- Prevention of false rejections on flaky, environmental, or pre-existing failures
"""

from pinocchio.execution.adapter import CIExecutionAdapter
from pinocchio.execution.attribution import attribute_execution_failure
from pinocchio.execution.classifier import classify_execution
from pinocchio.execution.models import (
    AttributedExecutionEvidence,
    AttributionCategory,
    CIExecutionOutcome,
    CIRunReport,
    TestResultRecord,
)

__all__ = [
    "AttributedExecutionEvidence",
    "AttributionCategory",
    "CIExecutionAdapter",
    "CIExecutionOutcome",
    "CIRunReport",
    "TestResultRecord",
    "attribute_execution_failure",
    "classify_execution",
]
