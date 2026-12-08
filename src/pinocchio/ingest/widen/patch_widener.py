"""Step 1 — Ingestion & Patch Widener.

Transforms:
    diff
      ↓
    changed lines
      ↓
    changed function/class
      ↓
    surrounding file/module context
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pinocchio.ingest.pr_models import IngestedPR
from pinocchio.ingest.widen.dependency_analyzer import (
    CodeDefinition,
    FileImports,
    extract_callees_from_node,
    extract_definitions,
    extract_error_handling_from_node,
    extract_imports,
    extract_symbols_from_text,
    find_callers_in_source,
)
from pinocchio.ingest.widen.diff_parser import parse_unified_diff


def extract_symbol_from_header(hdr: str) -> tuple[str, str] | None:
    """Extract enclosing function/class/struct/section from git diff hunk header @@ ... @@ <hdr>."""
    hdr = hdr.strip()
    if not hdr:
        return None
    # 1. Python def / async def
    m = re.search(r"\b(?:async\s+)?def\s+([A-Za-z0-9_]+)", hdr)
    if m:
        return (f"{m.group(1)}()", "function")
    # 2. Go func: func (c *Context) Method(...) or func Function(...)
    m = re.search(r"\bfunc\s+(?:\([^)]+\)\s*)?([A-Za-z0-9_]+)", hdr)
    if m:
        return (f"{m.group(1)}()", "function")
    # 3. Rust fn or impl or struct or enum
    m = re.search(r"\bfn\s+([A-Za-z0-9_]+)", hdr)
    if m:
        return (f"{m.group(1)}()", "function")
    m = re.search(r"\bimpl(?:\s*<[^>]+>)?\s+(?:[A-Za-z0-9_:]+\s+for\s+)?([A-Za-z0-9_:]+)", hdr)
    if m:
        return (m.group(1), "class")
    m = re.search(r"\b(?:pub\s+)?(?:struct|enum)\s+([A-Za-z0-9_]+)", hdr)
    if m:
        return (m.group(1), "class")
    # 4. JS/TS function or assignment
    m = re.search(r"([A-Za-z0-9_$.]+)\s*=\s*(?:async\s+)?function", hdr)
    if m:
        return (f"{m.group(1)}()", "function")
    m = re.search(r"\bfunction\s+([A-Za-z0-9_]+)", hdr)
    if m:
        return (f"{m.group(1)}()", "function")
    # 5. Class definition
    m = re.search(r"\bclass\s+([A-Za-z0-9_]+)", hdr)
    if m:
        return (m.group(1), "class")
    # 6. C/C++ function: [type] name(...)
    m = re.search(r"\b([A-Za-z0-9_]+)\s*\(", hdr)
    excluded = ("if", "for", "while", "switch", "printf", "sizeof", "return", "catch")
    if m and m.group(1) not in excluded:
        return (f"{m.group(1)}()", "function")
    # 7. Section header (markdown / rst / docs / config)
    clean_hdr = re.sub(r"^[#*=-]+\s*", "", hdr).strip()
    if (
        clean_hdr
        and len(clean_hdr) <= 50
        and not clean_hdr.startswith(("@@", "---", "+++", "{", "}"))
    ):
        return (clean_hdr, "section")
    return None


@dataclass
class ChangedSymbol:
    """A function, method, or class impacted by the patch."""

    symbol_name: str
    symbol_kind: str  # "function", "method", "class", "module", "section"
    enclosing_class: str | None
    start_line: int
    end_line: int
    changed_lines: list[tuple[int, int]]  # list of (start, end)
    surrounding_code: str
    callees: list[str] = field(default_factory=list)
    callers: list[str] = field(default_factory=list)
    error_handling: list[str] = field(default_factory=list)
    resolution_status: str = "ast_resolved"  # "ast_resolved", "diff_header_resolved", "fallback"
    fallback_reason: str | None = None

    @property
    def display_name(self) -> str:
        if self.enclosing_class:
            return f"{self.enclosing_class}.{self.symbol_name}()"
        if self.symbol_kind in ("function", "method") and not self.symbol_name.endswith("()"):
            return f"{self.symbol_name}()"
        return self.symbol_name

    @property
    def changed_lines_str(self) -> str:
        return ", ".join(f"{s}-{e}" if s != e else str(s) for s, e in self.changed_lines)


@dataclass
class WidenFileResult:
    """Widened structural context for a single changed file."""

    file_path: str
    status: str
    added_lines: list[str]
    deleted_lines: list[str]
    changed_line_ranges: list[tuple[int, int]]
    changed_symbols: list[ChangedSymbol] = field(default_factory=list)
    imports: FileImports = field(default_factory=FileImports)
    referenced_symbols: list[str] = field(default_factory=list)
    surrounding_file_context: str = ""


@dataclass
class WidenedPatchResult:
    """The complete result of Step 1 Patch Widening across the PR."""

    files: list[WidenFileResult] = field(default_factory=list)
    all_changed_symbols: list[str] = field(default_factory=list)
    all_referenced_symbols: list[str] = field(default_factory=list)
    all_callees: list[str] = field(default_factory=list)
    all_callers: list[str] = field(default_factory=list)
    all_imports: list[str] = field(default_factory=list)
    error_handling_contexts: list[str] = field(default_factory=list)


def widen_patch(ingested_pr: IngestedPR) -> WidenedPatchResult:
    """Perform Step 1: Widen PR diff into function/class and surrounding context."""
    parsed_diffs = parse_unified_diff(ingested_pr.unified_diff)
    diff_by_path = {d.path: d for d in parsed_diffs}

    widened_files: list[WidenFileResult] = []

    for file_info in ingested_pr.changed_files:
        file_path = file_info.filename
        file_diff = diff_by_path.get(file_path)

        # Get changed line ranges
        if file_diff:
            line_ranges = file_diff.changed_line_ranges
            added_lines = file_diff.added_lines
            deleted_lines = file_diff.deleted_lines
        else:
            # Fallback parse from patch_diff field
            fallback_parsed = parse_unified_diff(file_info.patch_diff)
            if fallback_parsed:
                line_ranges = fallback_parsed[0].changed_line_ranges
                added_lines = fallback_parsed[0].added_lines
                deleted_lines = fallback_parsed[0].deleted_lines
            else:
                line_ranges = []
                added_lines = []
                deleted_lines = []

        # Prefer head content (post-patch) or base content for inspecting surrounding context
        source_code = file_info.head_content or file_info.base_content or ""
        source_lines = source_code.splitlines()

        # Extract definitions in source
        definitions = extract_definitions(source_code)
        file_imports = extract_imports(source_code)

        # Referenced symbols in the patch changes
        diff_text_for_symbols = "\n".join(added_lines + deleted_lines)
        referenced_symbols = extract_symbols_from_text(diff_text_for_symbols)

        # Collect exact changed line numbers from added lines, or fall back to hunk ranges
        actual_changed_linenos: set[int] = set()
        if file_diff:
            for hunk in file_diff.hunks:
                for lineno, _ in hunk.added_lines:
                    actual_changed_linenos.add(lineno)
        if not actual_changed_linenos and line_ranges:
            for s, e in line_ranges:
                actual_changed_linenos.update(range(s, e + 1))

        # Map changed line ranges/linenos to enclosing function / method / class
        changed_symbols: list[ChangedSymbol] = []
        covered_symbols: set[str] = set()

        # Find candidates overlapping with changed linenos
        candidate_defs: list[CodeDefinition] = []
        for defn in definitions:
            if actual_changed_linenos:
                if any(defn.start_line <= lno <= defn.end_line for lno in actual_changed_linenos):
                    candidate_defs.append(defn)
            elif any(
                defn.start_line <= r_end and defn.end_line >= r_start
                for r_start, r_end in line_ranges
            ):
                candidate_defs.append(defn)

        # Sort candidate definitions so functions/methods with the tightest span come first
        candidate_defs.sort(
            key=lambda d: (
                0 if d.kind in ("function", "method", "async_function") else 1,
                (d.end_line - d.start_line),
            )
        )

        for matched_def in candidate_defs:
            if matched_def.qualified_name not in covered_symbols:
                # If we already have a function/method for this class, skip the enclosing class
                if matched_def.kind == "class" and any(
                    s.enclosing_class == matched_def.name for s in changed_symbols
                ):
                    continue

                covered_symbols.add(matched_def.qualified_name)

                # Extract surrounding code for this function/class
                # 1-indexed lines
                start_idx = max(0, matched_def.start_line - 1)
                end_idx = min(len(source_lines), matched_def.end_line)
                symbol_code = "\n".join(source_lines[start_idx:end_idx])

                # Callees & error handling
                callees = extract_callees_from_node(matched_def.node)
                error_handling = extract_error_handling_from_node(matched_def.node)

                # Callers inside same file
                callers = find_callers_in_source(definitions, matched_def.name)

                sym_changed_lines = [
                    (max(s, matched_def.start_line), min(e, matched_def.end_line))
                    for s, e in line_ranges
                    if matched_def.start_line <= e and matched_def.end_line >= s
                ]
                if not sym_changed_lines:
                    sym_changed_lines = [(matched_def.start_line, matched_def.end_line)]

                changed_symbols.append(
                    ChangedSymbol(
                        symbol_name=matched_def.name,
                        symbol_kind=matched_def.kind,
                        enclosing_class=matched_def.enclosing_class,
                        start_line=matched_def.start_line,
                        end_line=matched_def.end_line,
                        changed_lines=sym_changed_lines,
                        surrounding_code=symbol_code,
                        callees=callees,
                        callers=callers,
                        error_handling=error_handling,
                    )
                )

        # If no enclosing symbol was found from AST (e.g. non-Python or snippet AST offset),
        # attempt resolution from git diff hunk headers
        active_diff = file_diff
        if not active_diff and "fallback_parsed" in locals() and fallback_parsed:
            active_diff = fallback_parsed[0]
        if not changed_symbols and active_diff and active_diff.hunks:
            for hunk in active_diff.hunks:
                extracted = extract_symbol_from_header(hunk.header)
                if extracted:
                    sym_name, sym_kind = extracted
                    if sym_name not in covered_symbols:
                        covered_symbols.add(sym_name)
                        hunk_added = [line for _, line in hunk.added_lines]
                        hunk_code = "\n".join(hunk.context_lines + hunk_added)
                        changed_symbols.append(
                            ChangedSymbol(
                                symbol_name=sym_name,
                                symbol_kind=sym_kind,
                                enclosing_class=None,
                                start_line=hunk.new_line_range[0],
                                end_line=hunk.new_line_range[1],
                                changed_lines=[hunk.new_line_range],
                                surrounding_code=hunk_code,
                                callees=extract_symbols_from_text(hunk_code),
                                callers=[],
                                error_handling=[],
                                resolution_status="diff_header_resolved",
                                fallback_reason="ast_unmatched_or_non_python",
                            )
                        )

        # If still no enclosing symbol was found, fall back to module-level context
        if not changed_symbols and line_ranges:
            first_rng = line_ranges[0]
            start_l = max(1, first_rng[0] - 10)
            end_l = min(len(source_lines), first_rng[1] + 10)
            surrounding = "\n".join(source_lines[start_l - 1 : end_l])
            changed_symbols.append(
                ChangedSymbol(
                    symbol_name="<module>",
                    symbol_kind="module",
                    enclosing_class=None,
                    start_line=start_l,
                    end_line=end_l,
                    changed_lines=line_ranges,
                    surrounding_code=surrounding,
                    callees=[],
                    callers=[],
                    error_handling=[],
                    resolution_status="module_fallback",
                    fallback_reason="no_enclosing_symbol_in_diff_or_ast",
                )
            )

        # Surrounding file context: 15 lines before/after changed ranges or module header
        surrounding_context_parts: list[str] = []
        for sym in changed_symbols:
            surrounding_context_parts.append(
                f"### {file_path}: {sym.display_name} (lines {sym.start_line}-{sym.end_line})\n"
                f"```python\n{sym.surrounding_code}\n```"
            )
        surrounding_file_context = "\n\n".join(surrounding_context_parts)

        widened_files.append(
            WidenFileResult(
                file_path=file_path,
                status=file_info.status,
                added_lines=added_lines,
                deleted_lines=deleted_lines,
                changed_line_ranges=line_ranges,
                changed_symbols=changed_symbols,
                imports=file_imports,
                referenced_symbols=referenced_symbols,
                surrounding_file_context=surrounding_file_context,
            )
        )

    # Aggregate global patch widener insights
    all_changed_symbols: set[str] = set()
    all_referenced_symbols: set[str] = set()
    all_callees: set[str] = set()
    all_callers: set[str] = set()
    all_imports: set[str] = set()
    error_contexts: set[str] = set()

    for wf in widened_files:
        for sym in wf.changed_symbols:
            all_changed_symbols.add(sym.symbol_name)
            all_callees.update(sym.callees)
            all_callers.update(sym.callers)
            error_contexts.update(sym.error_handling)
        all_referenced_symbols.update(wf.referenced_symbols)
        all_imports.update(wf.imports.modules)
        all_imports.update(wf.imports.symbols.keys())

    return WidenedPatchResult(
        files=widened_files,
        all_changed_symbols=sorted(all_changed_symbols),
        all_referenced_symbols=sorted(all_referenced_symbols),
        all_callees=sorted(all_callees),
        all_callers=sorted(all_callers),
        all_imports=sorted(all_imports),
        error_handling_contexts=sorted(error_contexts),
    )
