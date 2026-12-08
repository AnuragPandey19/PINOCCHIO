"""Overfitting and Shortcut Patch Detection Engine for PINOCCHIO.

Identifies hallmark patterns of test-overfitting and superficial patches:
1. Test-specific branches: `if x == 42: return 10`
2. Test-specific constants: string/numeric literals introduced in the patch
   that exactly match literal values inside test cases.
3. Hardcoded expected outputs: trivial constant returns under specific inputs.
4. Bypassed general logic: early returns that short-circuit algorithm execution.
5. Incomplete generalization / narrow input checking.

Phase 1 Improvements:
- Conservative Signal Grouping: Correlated signals from the same syntactic construct
  are grouped into an evidence group and pooled via maximum severity.
- Defensive Return & Base-Case Contextual Handling: Legitimate null guards, empty collection
  checks, and recursion base cases are exempt from false shortcut penalties.
- Report-Only Semantics: The overfitting score is strictly a heuristic evidence signal,
  never a patch correctness verdict or calibrated probability.
"""

from __future__ import annotations

import ast
import logging
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pinocchio.ingest.widen.llm_understanding import StructuredPatchUnderstanding

logger = logging.getLogger(__name__)


class OverfittingSignalType(StrEnum):
    """Categorization of test-overfitting patterns."""

    TEST_SPECIFIC_BRANCH = "TEST_SPECIFIC_BRANCH"
    TEST_SPECIFIC_CONSTANT = "TEST_SPECIFIC_CONSTANT"
    HARDCODED_EXPECTED_OUTPUT = "HARDCODED_EXPECTED_OUTPUT"
    BYPASSED_GENERAL_LOGIC = "BYPASSED_GENERAL_LOGIC"
    NARROW_EQUALITY_CHECK = "NARROW_EQUALITY_CHECK"


@dataclass
class OverfittingSignal:
    """Individual evidence signal indicative of patch overfitting."""

    signal_type: OverfittingSignalType
    severity: float  # 0.0 to 1.0 weight
    snippet: str
    explanation: str
    line_number: int | None = None
    evidence_group: str = "ungrouped"

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_type": self.signal_type.value,
            "severity": self.severity,
            "snippet": self.snippet,
            "explanation": self.explanation,
            "line_number": self.line_number,
            "evidence_group": self.evidence_group,
        }


@dataclass
class OverfittingReport:
    """Aggregated report of overfitting analysis across the patch.

    NOTE: overfitting_score is a heuristic evidence score (0.0 to 1.0),
    NOT a calibrated probability P(overfitting) and NOT a final patch verdict.
    """

    overfitting_score: float  # 0.0 (clean) to 1.0 (heavily overfitted heuristic evidence)
    is_suspicious: bool
    signals: list[OverfittingSignal] = field(default_factory=list)
    grouped_signals: dict[str, list[OverfittingSignal]] = field(default_factory=dict)
    pooled_severities: dict[str, float] = field(default_factory=dict)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "overfitting_score": round(self.overfitting_score, 3),
            "is_suspicious": self.is_suspicious,
            "signals": [s.to_dict() for s in self.signals],
            "grouped_signals": {
                g: [s.to_dict() for s in sigs] for g, sigs in self.grouped_signals.items()
            },
            "pooled_severities": {g: round(sev, 3) for g, sev in self.pooled_severities.items()},
            "summary": self.summary,
        }


def extract_added_code_from_diff(patch_diff: str) -> list[tuple[int, str]]:
    """Extract added lines with approximate line numbers from a unified diff."""
    added_lines: list[tuple[int, str]] = []
    current_line = 0

    for line in patch_diff.splitlines():
        if line.startswith("@@"):
            # Parse @@ -a,b +c,d @@
            match = re.search(r"\+(\d+)", line)
            if match:
                current_line = int(match.group(1))
            continue

        if line.startswith("+") and not line.startswith("+++"):
            added_lines.append((current_line, line[1:]))
            current_line += 1
        elif not line.startswith("-"):
            current_line += 1

    return added_lines


STANDARD_BOUNDARY_CONSTANTS: set[Any] = {
    8,
    16,
    32,
    64,
    128,
    256,
    512,
    1024,
    2048,
    4096,
    8192,
    16384,
    32768,
    65536,
    200,
    201,
    204,
    301,
    302,
    304,
    400,
    401,
    403,
    404,
    405,
    416,
    500,
    502,
    503,
    100,
    1000,
    10000,
    80,
    443,
    8080,
    -1,
    0,
    1,
}

COMMON_IGNORED_TERMS: set[str] = {
    "utf-8",
    "ascii",
    "name",
    "id",
    "get",
    "post",
    "true",
    "false",
    "0",
    "1",
    "null",
    "none",
    "nullptr",
    "nil",
    "dtype",
    "shape",
    "axis",
    "self",
    "cls",
    "int",
    "float",
    "str",
    "bool",
    "len",
    "args",
    "kwargs",
    "value",
    "key",
}


def is_test_or_doc_filepath(path: str) -> bool:
    """Return True if path represents a test file, benchmark, documentation, or metadata."""
    p = path.lower().replace("\\", "/")
    test_markers = (
        "/test/",
        "/tests/",
        "/testing/",
        "test_",
        "_test.",
        "testcase",
        "tests.",
        "/fixtures/",
        "/fixture/",
        "/mock/",
        "/mocks/",
        "/t/",
        "/benchmarks/",
        "/benchmark/",
        "bench_",
    )
    if any(m in p for m in test_markers):
        return True
    doc_markers = (
        "doc/",
        "docs/",
        "news.d/",
        "changes",
        "readme",
        "release/",
        ".rst",
        ".md",
        ".txt",
        ".toml",
        ".yaml",
        ".yml",
        ".txt",
        ".toml",
        ".yaml",
        ".yml",
        "pixi.toml",
    )
    return any(p.startswith(m) or f"/{m}" in p or p.endswith(m) for m in doc_markers)


def parse_diff_by_files(patch_diff: str) -> list[tuple[str, list[tuple[int, str]]]]:
    """Parse unified diff into distinct files with their added lines."""
    files: list[tuple[str, list[tuple[int, str]]]] = []
    current_file = "unknown"
    current_lines: list[tuple[int, str]] = []
    current_lineno = 0

    for line in patch_diff.splitlines():
        if line.startswith("diff --git"):
            if current_lines:
                files.append((current_file, current_lines))
                current_lines = []
            m = re.search(r"b/(.*)$", line)
            current_file = m.group(1).strip() if m else "unknown"
            continue
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
            continue
        if line.startswith("+++ ") and not line.startswith("+++ b/"):
            current_file = line[4:].strip()
            continue
        if line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            if m:
                current_lineno = int(m.group(1))
            continue
        if line.startswith("+") and not line.startswith("+++"):
            current_lines.append((current_lineno, line[1:]))
            current_lineno += 1
        elif not line.startswith("-"):
            current_lineno += 1

    if current_lines:
        files.append((current_file, current_lines))

    return files


def analyze_constant_context(const: Any, prod_lines: list[tuple[int, str]]) -> str:
    """Analyze the syntactic context of a matching constant in production code.

    Returns:
    - 'HIGH_SUSPICION': Constant is directly returned or in a narrow guard returning it.
    - 'NARROW_EQUALITY': Constant is compared via equality == without defensive rationale.
    - 'BOUNDARY_EXEMPT': Constant is used in a relational inequality comparison (>, <, >=, <=)
                         or is a standard boundary constant (powers of 2, status codes).

    - 'GENERAL_EXPRESSION': Constant appears within a generalized mathematical expression,
                            formula, or function call without direct return or equality gating.
    """
    s_const = str(const)
    regex_const = re.escape(s_const)

    for _lineno, line in prod_lines:
        clean = line.strip()
        if not re.search(rf"\b{regex_const}\b", clean) and s_const not in clean:
            continue

        # 1. Direct return: `return <const>` or `return ..., <const>`
        if re.search(rf"return\s+.*?\b{regex_const}\b", clean) and (
            re.match(rf"^\s*return\s+[\"']?{regex_const}[\"']?\s*;?$", clean)
            or re.match(rf"^\s*return\s*\([^)]*{regex_const}[^)]*\)", clean)
        ):
            return "HIGH_SUSPICION"

        # 2. Narrow equality comparison: `if x == <const>:`
        if re.search(rf"==\s*[\"']?{regex_const}[\"']?", clean) or re.search(
            rf"[\"']?{regex_const}[\"']?\s*==", clean
        ):
            if const in STANDARD_BOUNDARY_CONSTANTS:
                return "BOUNDARY_EXEMPT"
            return "NARROW_EQUALITY"

        # 3. Relational boundary comparison: `if x > <const>:` or `<const> <= x`
        if re.search(rf"[><]=?\s*{regex_const}", clean) or re.search(
            rf"{regex_const}\s*[><]=", clean
        ):
            return "BOUNDARY_EXEMPT"

        # 4. Standard boundary constant in general logic
        if const in STANDARD_BOUNDARY_CONSTANTS:
            return "BOUNDARY_EXEMPT"

    return "GENERAL_EXPRESSION"


def extract_literals_from_text(code_text: str) -> set[Any]:
    """Extract string and numeric literals using python AST parser or regex."""
    literals: set[Any] = set()
    try:
        tree = ast.parse(code_text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value not in (
                None,
                True,
                False,
                0,
                1,
                "",
                " ",
                [],
            ):
                literals.add(node.value)
    except SyntaxError:
        # Regex fallback for non-python snippets
        str_matches = re.findall(r'["\']([^"\']{3,})["\']', code_text)
        num_matches = re.findall(r"\b(\d{2,})\b", code_text)
        literals.update(str_matches)
        literals.update(int(n) for n in num_matches)

    return literals


def is_defensive_or_base_case(
    condition_snippet: str,
    return_snippet: str | None = None,
) -> bool:
    """Determine whether a branch represents a legitimate defensive guard or recursion base case.

    Exempts standard software engineering patterns from false overfitting signals:
    1. Null/None checks: `if (x == null)`, `if x is None`, `if (!x)`
    2. Empty container/length checks: `if not items:`, `if (str.isEmpty())`, `if len(arr) == 0:`
    3. Recursion / boundary base cases: `if (n <= 0)`, `if (n == 0)`, `if (index < 0)`
    4. Guard clauses returning standard defaults: None/null, 0, 1, false, empty string/list
    """
    cond = condition_snippet.strip()
    if not return_snippet and "return" in cond:
        return_snippet = cond[cond.index("return") :]

    # 1. Defensive Null / None checks
    if re.search(r"\b(null|None|nullptr|nil)\b", cond, re.IGNORECASE):
        return True
    if re.search(r"\b(isNull|nonNull)\s*\(", cond, re.IGNORECASE):
        return True

    # 2. Empty container / length checks
    if re.search(
        r"^\s*if\s*\(?\s*(?:not\s+[A-Za-z0-9_.]+|!\s*[A-Za-z0-9_.]+)\s*\)?\s*(?::|\{)?(?:\s*return\b.*)?$",
        cond,
    ):
        return True
    if re.search(r"\b(isEmpty|empty)\s*\(\s*\)", cond, re.IGNORECASE):
        return True
    if re.search(
        r"\b(length|size|count)\b(?:\s*\(\s*\))?\s*(==|<=|<)\s*0?\b",
        cond,
        re.IGNORECASE,
    ):
        return True
    if re.search(r"\blen\s*\([A-Za-z0-9_.]+\)\s*(==|<=|<)\s*0?\b", cond):
        return True

    # 3. Recursion / numeric boundary checks on standard counters/indices
    counter_pattern = re.compile(
        r"^\s*if\s*\(?\s*([A-Za-z0-9_.]+)\s*(<=|<|==)\s*(-?1|0|1)\s*\)?\s*(?::|\{)?(?:\s*return\b.*)?$",
    )
    m = counter_pattern.match(cond)
    if m:
        var_name = m.group(1).lower()
        is_counter_var = any(
            c in var_name
            for c in (
                "n",
                "i",
                "j",
                "k",
                "index",
                "idx",
                "len",
                "length",
                "size",
                "count",
                "pos",
                "offset",
                "depth",
                "level",
                "step",
                "val",
                "value",
            )
        )
        if is_counter_var and return_snippet:
            ret_clean = return_snippet.replace("return", "").rstrip(";").strip()
            if ret_clean in (
                "0",
                "1",
                "-1",
                "None",
                "null",
                "false",
                "true",
                "False",
                "True",
                "[]",
                "{}",
                '""',
                "''",
            ):
                return True

    # 4. Standard boundary / protocol status checks returning standard defaults
    status_pattern = re.compile(
        r"^\s*if\s*\(?\s*([A-Za-z0-9_.]+)\s*(==|!=)\s*(\d{2,})\s*\)?\s*(?::|\{)?(?:\s*return\b.*)?$",
    )
    sm = status_pattern.match(cond)
    if sm:
        try:
            status_code = int(sm.group(3))
            if status_code in STANDARD_BOUNDARY_CONSTANTS and return_snippet:
                ret_clean = return_snippet.replace("return", "").rstrip(";").strip()
                if ret_clean in (
                    "",
                    "None",
                    "null",
                    "false",
                    "true",
                    "False",
                    "True",
                    "0",
                    "1",
                    "-1",
                    "[]",
                    "{}",
                    '""',
                    "''",
                ):
                    return True
        except (ValueError, TypeError):
            pass

    return False


def detect_overfitting_signals(
    patch_diff: str,
    test_files_content: dict[str, str],
    understanding: StructuredPatchUnderstanding | None = None,
) -> OverfittingReport:
    """Analyze a patch diff against test files and intent to detect overfitting signals.

    Applies conservative signal grouping and maximum-severity pooling across correlated
    syntactic constructs, while exempting legitimate defensive guards and base cases.
    """
    signals: list[OverfittingSignal] = []

    # Separate production code changes from test and documentation additions
    diff_files = parse_diff_by_files(patch_diff)
    prod_added_lines: list[tuple[int, str]] = []
    test_added_lines: list[tuple[int, str]] = []
    if not diff_files:
        prod_added_lines = extract_added_code_from_diff(patch_diff)
    else:
        for fpath, lines in diff_files:
            if is_test_or_doc_filepath(fpath):
                test_added_lines.extend(lines)
            else:
                prod_added_lines.extend(lines)

    # Only production lines undergo branch/guard/return overfitting analysis
    added_lines = prod_added_lines

    # 1. Harvest all test-specific literals from retrieved test code AND test-file diff additions
    test_literals: set[Any] = set()
    for test_content in test_files_content.values():
        test_literals.update(extract_literals_from_text(test_content))
    if test_added_lines:
        test_full_code = "\n".join(code for _, code in test_added_lines)
        test_literals.update(extract_literals_from_text(test_full_code))

    # 2. Check for Test-Specific Branches and Narrow Equality Checks
    # Patterns: Python `if x == <val>: return <val>` or Java `if (x == <val>) return <val>;`
    branch_pattern = re.compile(
        r"^\s*if\s*(?:\(\s*([A-Za-z0-9_.]+)\s*(==|!=)\s*([\"'\w.-]+)\s*\)|"
        r"([A-Za-z0-9_.]+)\s*(==|in)\s*([\"'][^\"']+[\"']|\d+))\s*(?::|\{)?\s*(?:return\s+([^\n;]+))?",
        re.MULTILINE,
    )
    # Compound pattern: `if a == 1 and b == -5 and c == 6:` or `if (a == 1 && b == -5 && c == 6)`
    compound_eq_pattern = re.compile(
        r"^\s*if\s*\(?(?:[A-Za-z0-9_.]+\s*==\s*[-]?\d+\.?\d*"
        r"(?:\s+(?:and|&&)\s+[A-Za-z0-9_.]+\s*==\s*[-]?\d+\.?\d*)+)\s*\)?\s*(?::|\{)?",
    )

    # Track active and last branch context to group subsequent returns, constants,
    # and short-circuits
    active_branch_grp: str | None = None
    last_branch_grp: str | None = None
    branch_is_defensive = False

    for lineno, line in added_lines:
        line_clean = line.strip()

        # Check for compound equality guard (multi-param constant check)
        compound_match = compound_eq_pattern.match(line_clean)
        if compound_match:
            branch_grp = f"branch_shortcut:line_{lineno}"
            active_branch_grp = branch_grp
            last_branch_grp = branch_grp
            branch_is_defensive = False

            eq_vals = re.findall(
                r"([A-Za-z0-9_.]+)\s*==\s*([-]?\d+\.?\d*)",
                line_clean,
            )
            vals_str = ", ".join(f"{v}=={c}" for v, c in eq_vals)
            signals.append(
                OverfittingSignal(
                    signal_type=OverfittingSignalType.NARROW_EQUALITY_CHECK,
                    severity=0.90,
                    line_number=lineno,
                    snippet=line_clean,
                    explanation=(
                        f"Compound equality guard checks multiple parameters against exact "
                        f"constants ({vals_str}). Classic test-overfitting pattern."
                    ),
                    evidence_group=branch_grp,
                )
            )
            signals.append(
                OverfittingSignal(
                    signal_type=OverfittingSignalType.TEST_SPECIFIC_BRANCH,
                    severity=0.85,
                    line_number=lineno,
                    snippet=line_clean,
                    explanation=(
                        "Patch introduces a narrow compound condition matching specific "
                        "test inputs."
                    ),
                    evidence_group=branch_grp,
                )
            )
            continue

        # Check for single-variable branch matching
        match = branch_pattern.match(line_clean)
        if match:
            g = match.groups()
            if g[0] is not None:
                _var_name, op, test_val = g[0], g[1], g[2]
            else:
                _var_name, op, test_val = g[3], g[4], g[5]
            _return_val = g[6]

            # Determine if this branch is a legitimate defensive guard or base case
            next_return: str | None = _return_val
            if not next_return:
                for next_lno, next_l in added_lines:
                    if next_lno in (lineno + 1, lineno + 2) and "return" in next_l:
                        next_return = next_l.strip()
                        break

            if is_defensive_or_base_case(line_clean, next_return):
                branch_is_defensive = True
                active_branch_grp = None
                last_branch_grp = None
                continue

            # Check if this branch is an error-raising guard clause
            is_defensive_raise = any(kw in line_clean for kw in ("raise ", "throw ", "abort"))
            for next_lineno, next_line in added_lines:
                if next_lineno in (lineno + 1, lineno + 2) and any(
                    kw in next_line for kw in ("raise ", "throw ", "abort")
                ):
                    is_defensive_raise = True
                    break

            if is_defensive_raise:
                branch_is_defensive = True
                active_branch_grp = None
                last_branch_grp = None
                continue

            branch_grp = f"branch_shortcut:line_{lineno}"
            active_branch_grp = branch_grp
            last_branch_grp = branch_grp
            branch_is_defensive = False

            signals.append(
                OverfittingSignal(
                    signal_type=OverfittingSignalType.TEST_SPECIFIC_BRANCH,
                    severity=0.85,
                    line_number=lineno,
                    snippet=line_clean,
                    explanation=(
                        f"Patch introduces narrow condition on specific literal '{test_val}' "
                        f"using '{op}' operator with direct early exit."
                    ),
                    evidence_group=branch_grp,
                )
            )
            continue

        # Check for general if conditions that might be defensive
        if line_clean.startswith("if ") or line_clean.startswith("if("):
            next_return = None
            for next_lno, next_l in added_lines:
                if next_lno in (lineno + 1, lineno + 2) and "return" in next_l:
                    next_return = next_l.strip()
                    break
            if is_defensive_or_base_case(line_clean, next_return):
                branch_is_defensive = True
                active_branch_grp = None
                last_branch_grp = None
                continue

        # 3. Check for Hardcoded Return values under narrow guards
        if line_clean.startswith("return "):
            if branch_is_defensive:
                # Part of an exempt defensive guard or recursion base case
                continue

            ret_val = line_clean.replace("return ", "").rstrip(";").strip()
            is_tuple_const = re.match(r"^\([\d., ]+\)$", ret_val)
            is_none_return = ret_val in ("None", "null")
            is_simple_const = re.match(
                r"^([\"'][^\"']*[\"']|\d{2,}|false|true|0)$",
                ret_val,
                re.IGNORECASE,
            )

            # Determine evidence group for return
            ret_group = active_branch_grp or last_branch_grp or f"return_override:line_{lineno}"

            if is_tuple_const or is_simple_const:
                signals.append(
                    OverfittingSignal(
                        signal_type=OverfittingSignalType.HARDCODED_EXPECTED_OUTPUT,
                        severity=0.60,
                        line_number=lineno,
                        snippet=line_clean,
                        explanation=(
                            f"Hardcoded literal return value '{ret_val}' without generalized "
                            "computation."
                        ),
                        evidence_group=ret_group,
                    )
                )
            elif is_none_return and (active_branch_grp is not None or last_branch_grp is not None):
                signals.append(
                    OverfittingSignal(
                        signal_type=OverfittingSignalType.HARDCODED_EXPECTED_OUTPUT,
                        severity=0.50,
                        line_number=lineno,
                        snippet=line_clean,
                        explanation=(
                            f"Returns {ret_val} under a narrow guard — matches expected "
                            "test output."
                        ),
                        evidence_group=ret_group,
                    )
                )

            active_branch_grp = None
            branch_is_defensive = False

    # 4. Check for Test-Specific Constants Matching Test Files (Context-Aware)
    prod_full_code = "\n".join(code for _, code in prod_added_lines)
    patch_literals = extract_literals_from_text(prod_full_code)

    matching_test_constants = (patch_literals.intersection(test_literals)) - COMMON_IGNORED_TERMS

    for const in matching_test_constants:
        if str(const).lower() in COMMON_IGNORED_TERMS:
            continue

        context = analyze_constant_context(const, prod_added_lines)
        if context in ("BOUNDARY_EXEMPT", "GENERAL_EXPRESSION"):
            continue

        severity = 0.80 if context == "HIGH_SUSPICION" else 0.65
        const_grp = f"test_constant:{const}"
        if last_branch_grp is not None and str(const) in prod_full_code:
            const_grp = last_branch_grp

        signals.append(
            OverfittingSignal(
                signal_type=OverfittingSignalType.TEST_SPECIFIC_CONSTANT,
                severity=severity,
                snippet=f"Constant: {const!r} ({context})",
                explanation=(
                    f"Literal {const!r} in production code directly matches a test fixture "
                    f"under {context.lower().replace('_', ' ')} context."
                ),
                evidence_group=const_grp,
            )
        )

    # 5. Check for Bypassed General Logic
    has_branch = any(s.signal_type == OverfittingSignalType.TEST_SPECIFIC_BRANCH for s in signals)
    if len(added_lines) <= 3 and any("return" in line for _, line in added_lines) and has_branch:
        bypass_grp = last_branch_grp or active_branch_grp or "bypass_general_logic"
        signals.append(
            OverfittingSignal(
                signal_type=OverfittingSignalType.BYPASSED_GENERAL_LOGIC,
                severity=0.70,
                snippet=added_lines[0][1].strip(),
                explanation=(
                    "Patch solely inserts a 1-3 line shortcut exit, bypassing the "
                    "primary logic flow of the function."
                ),
                evidence_group=bypass_grp,
            )
        )

    # 6. Cross-reference with LLM intent if available
    if understanding is not None and understanding.suspected_edge_cases and signals:
        logger.debug(
            f"Overfitting detected alongside {len(understanding.suspected_edge_cases)} "
            "suspected edge cases."
        )

    # 7. Conservative Signal Grouping & Maximum-Severity Pooling
    if not signals:
        return OverfittingReport(
            overfitting_score=0.0,
            is_suspicious=False,
            signals=[],
            grouped_signals={},
            pooled_severities={},
            summary="Clean patch: No test-specific branches or hardcoded overrides detected.",
        )

    grouped_signals: dict[str, list[OverfittingSignal]] = {}
    for s in signals:
        grp = s.evidence_group or "ungrouped"
        grouped_signals.setdefault(grp, []).append(s)

    # Within each group, apply maximum-severity pooling
    pooled_severities: dict[str, float] = {
        grp: max(s.severity for s in sigs) for grp, sigs in grouped_signals.items()
    }

    # 8. Compute Aggregate Overfitting Score over Pooled Evidence Groups
    # Nonlinear saturation product over distinct evidence groups treated as non-duplicative
    # for aggregation (pooling prevents duplicate counting without asserting independence)
    combined_score = 1.0
    for group_sev in pooled_severities.values():
        combined_score *= 1.0 - (group_sev * 0.6)
    final_score = min(1.0, max(0.0, 1.0 - combined_score))

    is_suspicious = final_score >= 0.50
    signal_names = ", ".join(dict.fromkeys(s.signal_type.value for s in signals))
    summary = (
        f"Suspicious patch patterns detected ({signal_names}). "
        f"Overfitting risk score: {final_score:.2f}."
        if is_suspicious
        else f"Minor constant matches detected. Overfitting risk score: {final_score:.2f}."
    )

    return OverfittingReport(
        overfitting_score=final_score,
        is_suspicious=is_suspicious,
        signals=signals,
        grouped_signals=grouped_signals,
        pooled_severities=pooled_severities,
        summary=summary,
    )
