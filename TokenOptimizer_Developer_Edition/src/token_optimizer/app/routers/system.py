"""System diagnostics and health router."""

from __future__ import annotations

import os
import platform
import sys
from typing import Any, Dict, List

from fastapi import APIRouter

import token_optimizer
from token_optimizer import TokenOptimizer, __version__
from token_optimizer.app.models import DoctorComponentStatus, SystemDiagnosticResponse

router = APIRouter(prefix="/api/system", tags=["System"])


@router.get("/doctor", response_model=SystemDiagnosticResponse)
def get_system_diagnostics() -> SystemDiagnosticResponse:
    """Runs doctor diagnostic checks and returns complete system environment state."""
    components: List[DoctorComponentStatus] = []

    # 1. Python runtime
    py_ok = sys.version_info >= (3, 9)
    components.append(
        DoctorComponentStatus(
            name="Python Runtime",
            status="PASS" if py_ok else "FAIL",
            details=f"Python {platform.python_version()} (requires >= 3.9)",
            is_ok=py_ok,
        )
    )

    # 2. Standard library modules
    stdlib_modules = ["ast", "dataclasses", "enum", "math", "re", "pathlib", "json"]
    stdlib_missing = []
    for mod in stdlib_modules:
        try:
            __import__(mod)
        except ImportError:
            stdlib_missing.append(mod)
    components.append(
        DoctorComponentStatus(
            name="Standard Library Core",
            status="PASS" if not stdlib_missing else "FAIL",
            details=f"Active modules: {', '.join(stdlib_modules)}",
            is_ok=len(stdlib_missing) == 0,
        )
    )

    # 3. Tiktoken
    try:
        import tiktoken
        tik_ok = True
        tik_ver = f"Installed (v{getattr(tiktoken, '__version__', 'latest')})"
    except ImportError:
        tik_ok = False
        tik_ver = "Not installed (calibrated regex heuristic fallback active)"
    components.append(
        DoctorComponentStatus(
            name="Fast BPE Tokenizer (tiktoken)",
            status="AVAILABLE" if tik_ok else "OPTIONAL_FALLBACK",
            details=tik_ver,
            is_ok=True,
        )
    )

    # 4. Tree-Sitter Core
    try:
        import tree_sitter
        ts_ok = True
        ts_ver = f"Installed (v{getattr(tree_sitter, '__version__', 'latest')})"
    except ImportError:
        ts_ok = False
        ts_ver = "Not installed (Python AST fully operational)"
    components.append(
        DoctorComponentStatus(
            name="Tree-Sitter Multi-Language Core",
            status="AVAILABLE" if ts_ok else "OPTIONAL_FALLBACK",
            details=ts_ver,
            is_ok=True,
        )
    )

    # 5. Tree-Sitter Grammars
    grammars = {
        "Python": "tree_sitter_python",
        "JavaScript": "tree_sitter_javascript",
        "TypeScript": "tree_sitter_typescript",
        "Java": "tree_sitter_java",
        "C": "tree_sitter_c",
        "C++": "tree_sitter_cpp",
    }
    avail_grammars = []
    for name, pkg in grammars.items():
        try:
            __import__(pkg)
            avail_grammars.append(name)
        except ImportError:
            pass
    components.append(
        DoctorComponentStatus(
            name="Language Grammars",
            status=f"{len(avail_grammars)}/{len(grammars)} Grammars Active",
            details=f"Active: {', '.join(avail_grammars)}" if avail_grammars else "None installed (Python stdlib active)",
            is_ok=True,
        )
    )

    # 6. Optimizer Initialization
    try:
        opt = TokenOptimizer()
        init_ok = True
        init_msg = "Initialized successfully without external services or credentials"
    except Exception as ex:
        init_ok = False
        init_msg = f"Initialization error: {ex}"
    components.append(
        DoctorComponentStatus(
            name="TokenOptimizer Engine Initialization",
            status="PASS" if init_ok else "FAIL",
            details=init_msg,
            is_ok=init_ok,
        )
    )

    is_healthy = py_ok and len(stdlib_missing) == 0 and init_ok

    return SystemDiagnosticResponse(
        package_name="token-optimizer",
        package_version=__version__,
        python_version=platform.python_version(),
        operating_system=f"{platform.system()} {platform.release()}",
        machine=platform.machine(),
        components=components,
        is_healthy=is_healthy,
    )
