"""Step 3 — Output Generator: produces the official context.md file.

Renders the complete, optimized context bundle with exact reproducibility metadata.
"""

from __future__ import annotations

from pathlib import Path

from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio_research.context.bundle import ContextBundle


def generate_context_markdown(bundle: ContextBundle) -> str:
    """Format the optimized context bundle into the official context.md markdown string."""
    pr = bundle.ingested_pr
    meta = pr.metadata
    widened = bundle.widened_result
    understanding = bundle.understanding
    report = bundle.pruning_report

    lines: list[str] = []

    # Title
    lines.append("# PINOCCHIO Optimized Context\n")

    # Run Information
    lines.append("## Run Information\n")
    lines.append(f"- **Run ID:** `{bundle.run_id}`")
    lines.append(f"- **Input Mode:** `{meta.input_mode.capitalize()}`")
    lines.append(f"- **Repository:** `{meta.repo_owner}/{meta.repo_name}`")
    if meta.source_repo_path:
        lines.append(f"- **Local Repository:** `{meta.source_repo_path}`")
    if meta.pr_number > 0:
        pr_url = (
            meta.html_url
            or f"https://github.com/{meta.repo_owner}/{meta.repo_name}/pull/{meta.pr_number}"
        )
        lines.append(f"- **Pull Request:** `#{meta.pr_number}` ([PR Link]({pr_url}))")
    else:
        lines.append("- **Pull Request:** `Manual Patch`")
    lines.append(f"- **Base Commit:** `{meta.base_sha}`")
    lines.append(f"- **Head Commit:** `{meta.head_sha}`")
    lines.append(f"- **Generated At:** `{bundle.generated_at}`")
    lines.append(f"- **Primary Language:** `{pr.primary_language}`\n")

    # Bug / Issue
    lines.append("## Bug / Issue\n")
    if meta.linked_issues:
        lines.append(f"**Linked Issues:** {', '.join(f'#{i}' for i in meta.linked_issues)}\n")
    if meta.issue_text.strip():
        lines.append(f"{meta.issue_text.strip()}\n")
    elif meta.body.strip():
        lines.append(f"{meta.body.strip()}\n")
    else:
        lines.append("Bug Report: Not available\n")

    # Patch Summary & Intent Understanding
    lines.append("## Patch Summary\n")
    lines.append(f"- **Intent / Problem Addressed:** {understanding.intent}")
    lines.append(f"- **Changed Behavior:** {understanding.changed_behavior}")
    conf_pct = f"{understanding.confidence * 100:.0f}%"
    lines.append(
        f"- **Self-Reported Understanding Confidence (llm_understanding_confidence):** {conf_pct} "
        "(Note: Patch understanding confidence, not final P(correct) verdict confidence)"
    )
    if understanding.assumptions:
        lines.append(f"- **Identified Assumptions:** {', '.join(understanding.assumptions)}")
    if understanding.suspected_edge_cases:
        lines.append(f"- **Suspected Edge Cases:** {', '.join(understanding.suspected_edge_cases)}")
    if understanding.uncertainties:
        lines.append(f"- **Reported Uncertainties:** {', '.join(understanding.uncertainties)}")
    lines.append("")

    # Changed Files
    lines.append("## Changed Files\n")
    lines.append("| File Path | Status | Additions | Deletions |")
    lines.append("|---|---|---|---|")
    for f in pr.changed_files:
        lines.append(f"| `{f.filename}` | {f.status} | +{f.additions} | -{f.deletions} |")
    lines.append("")

    # Changed Functions / Classes
    lines.append("## Changed Functions / Classes\n")
    found_symbols = False
    for wf in widened.files:
        if wf.changed_symbols:
            found_symbols = True
            lines.append(f"### `{wf.file_path}`\n")
            for sym in wf.changed_symbols:
                lines.append(f"- **{sym.symbol_kind.capitalize()}:** `{sym.display_name}`")
                lines.append(
                    f"  - **Changed Lines:** `{sym.changed_lines_str}` "
                    f"(Span: lines {sym.start_line}–{sym.end_line})"
                )
                if sym.callees:
                    callees_str = ", ".join(f"`{c}`" for c in sym.callees)
                    lines.append(f"  - **Callees (functions called):** {callees_str}")
                if sym.callers:
                    callers_str = ", ".join(f"`{c}`" for c in sym.callers)
                    lines.append(f"  - **Callers (in-file callers):** {callers_str}")
                if sym.error_handling:
                    err_str = ", ".join(f"`{e}`" for e in sym.error_handling)
                    lines.append(f"  - **Nearby Error Handling:** {err_str}")
            lines.append("")

    if not found_symbols:
        lines.append("_No enclosed function or class definitions detected (module-level)._\n")

    # Patch Diff
    lines.append("## Patch Diff\n")
    lines.append("```diff")
    diff_text = (
        pr.unified_diff.strip()
        if pr.unified_diff
        else "\n".join(f.patch_diff for f in pr.changed_files)
    )
    lines.append(diff_text or "# No diff available")
    lines.append("```\n")

    # Widened Patch Context & Surrounding Scope
    lines.append("## Widened Patch Context & Surrounding Scope\n")
    for wf in widened.files:
        if wf.surrounding_file_context:
            lines.append(wf.surrounding_file_context)
            lines.append("")

    # Structural Dependencies & Call Graph
    lines.append("## Structural Dependencies & Call Graph\n")
    callees_str = (
        ", ".join(f"`{c}`" for c in widened.all_callees) if widened.all_callees else "None"
    )
    callers_str = (
        ", ".join(f"`{c}`" for c in widened.all_callers) if widened.all_callers else "None"
    )
    imports_str = (
        ", ".join(f"`{m}`" for m in widened.all_imports[:12]) if widened.all_imports else "None"
    )
    syms_str = (
        ", ".join(f"`{s}`" for s in widened.all_referenced_symbols[:15])
        if widened.all_referenced_symbols
        else "None"
    )
    lines.append(f"- **Directly Called Functions (Callees):** {callees_str}")
    lines.append(f"- **Direct Callers:** {callers_str}")
    lines.append(f"- **Imported Modules:** {imports_str}")
    lines.append(f"- **Referenced Symbols in Patch:** {syms_str}")
    if widened.error_handling_contexts:
        errs_str = ", ".join(f"`{e}`" for e in widened.error_handling_contexts)
        lines.append(f"- **Error Handling Blocks:** {errs_str}")
    lines.append("")

    # Relevant Tests
    lines.append("## Relevant Tests\n")
    test_chunks = [c for c in bundle.selected_chunks if c.chunk.chunk_type == "test"]
    if test_chunks:
        for tc in test_chunks:
            lines.append(f"### Test: `{tc.chunk_id}` (Tokens: {tc.token_count})")
            lines.append(f"**Justification:** {tc.relevance_reason}")
            lines.append(f"```python\n{tc.chunk.content}\n```\n")
    elif pr.relevant_test_files:
        lines.append("Discovered test files in repository tree:\n")
        for tf in pr.relevant_test_files[:8]:
            lines.append(f"- `{tf}`")
        lines.append("")
    else:
        lines.append("_No standalone test suites identified._\n")

    # CI / Workflow Configuration
    lines.append("## CI / Workflow Configuration\n")
    if pr.ci_workflows:
        for wf_path, wf_content in pr.ci_workflows.items():
            lines.append(f"### Workflow: `{wf_path}`\n")
            lines.append(f"```yaml\n{wf_content[:1500]}\n```\n")
    else:
        lines.append("_No CI workflow configuration files (.github/workflows) present._\n")

    # Retrieved Repository Context (RRF Ranked)
    lines.append("## Retrieved Repository Context (RRF Ranked)\n")
    lines.append(
        "| Chunk ID | Type | Method | BM25 Rank | Dense Rank | "
        "RRF Score | Protected | Tokens | Justification |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for rc in bundle.selected_chunks:
        b_rank_str = str(rc.bm25_rank) if rc.bm25_rank is not None else "-"
        d_rank_str = str(rc.dense_rank) if rc.dense_rank is not None else "-"
        prot_str = "Yes" if rc.protected else "No"
        lines.append(
            f"| `{rc.chunk_id}` | {rc.chunk.chunk_type} | {rc.retrieval_method} | "
            f"{b_rank_str} | {d_rank_str} | {rc.rrf_score:.4f} | "
            f"{prot_str} | {rc.token_count} | {rc.relevance_reason} |"
        )
    lines.append("")

    lines.append("### Retrieved Code Snippets\n")
    for rc in bundle.selected_chunks:
        span_str = f"{rc.chunk.file}:{rc.chunk.start_line}-{rc.chunk.end_line}"
        lines.append(f"#### `{rc.chunk_id}` ({span_str})")
        lines.append(f"**Reason:** {rc.relevance_reason} | **Tokens:** {rc.token_count}")
        lang = "python" if rc.chunk.file.endswith(".py") else "text"
        lines.append(f"```{lang}\n{rc.chunk.content}\n```\n")

    # Overfitting Signal Analysis
    if bundle.overfitting_report is not None:
        lines.append("## Overfitting & Shortcut Signal Analysis\n")
        o_rep = bundle.overfitting_report
        lines.append(f"- **Overfitting Risk Score:** `{o_rep.overfitting_score:.2f}` / 1.00")
        lines.append(f"- **Assessment:** {o_rep.summary}\n")
        if o_rep.signals:
            lines.append("### Detected Overfitting Signals\n")
            lines.append("| Signal Type | Severity | Code Snippet | Explanation |")
            lines.append("|---|---|---|---|")
            for sig in o_rep.signals:
                snip_escaped = sig.snippet.replace("|", "\\|").replace("\n", " ")
                lines.append(
                    f"| `{sig.signal_type.value}` | {sig.severity:.2f} | "
                    f"`{snip_escaped}` | {sig.explanation} |"
                )
            lines.append("")
        else:
            lines.append(
                "_No test-specific branches, constant memorization, or shortcuts detected._\n"
            )

    # Pruning & Token Budget Summary
    lines.append("## Pruning & Token Budget Summary\n")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append(f"| **Configured Token Budget** | {report.max_budget} |")
    lines.append(f"| **Tokens Before Pruning** | {report.tokens_before} |")
    lines.append(f"| **Tokens After Pruning** | {report.tokens_after} |")
    pct = round((report.tokens_after / report.max_budget) * 100, 1) if report.max_budget else 0
    lines.append(f"| **Budget Utilization** | {pct}% |")
    lines.append(f"| **Chunks Before Pruning** | {report.chunks_before} |")
    lines.append(f"| **Chunks After Pruning** | {report.chunks_after} |")
    lines.append(f"| **Protected Chunks Kept** | {report.protected_chunks_kept} |")
    lines.append(f"| **Pruned Chunks Count** | {report.pruned_chunks_count} |")
    lines.append("")

    lines.append("### Evidence Retention Breakdown\n")
    if report.chunks_before == 0:
        lines.append(
            "- **Important Evidence Retained:** N/A (0 candidate chunks retrieved from repository)"
        )
        lines.append("- **Relevant Tests Retained:** N/A (0 candidate chunks)")
        lines.append("- **Changed Functions Retained:** N/A (0 candidate chunks)")
        lines.append("- **Dependencies Retained:** N/A (0 candidate chunks)\n")
    else:
        ev_status = "YES" if report.important_evidence_retained else "NO"
        test_status = "YES" if report.relevant_test_retained else "NO"
        func_status = "YES" if report.changed_function_retained else "NO"
        dep_status = "YES" if report.dependency_retained else "NO"
        lines.append(f"- **Important Evidence Retained:** {ev_status}")
        if report.protected_tests_kept > 0:
            lines.append(
                f"- **Relevant Tests Retained:** {test_status} "
                f"({report.protected_tests_kept} chunk(s))"
            )
        else:
            lines.append("- **Relevant Tests:** None identified in repository")
            lines.append("- **Test Evidence Retention:** N/A")
        lines.append(
            f"- **Changed Functions Retained:** {func_status} "
            f"({report.protected_functions_kept} chunk(s))"
        )
        lines.append(
            f"- **Dependencies Retained:** {dep_status} "
            f"({report.protected_dependencies_kept} chunk(s))\n"
        )

    lines.append("### Pruning Decisions Accounting\n")
    lines.append(f"- **Duplicates Removed:** {report.duplicates_removed}")
    lines.append(f"- **Low Relevance Filtered:** {report.low_relevance_removed}")
    lines.append(f"- **Budget Constraints Pruned:** {report.budget_exceeded_removed}\n")

    # Runtime Observability
    lines.append("## Runtime\n")
    rt = bundle.runtime_status or LLMRuntimeStatus()
    lines.append(f"- LLM Enabled: {'true' if rt.enabled else 'false'}")
    lines.append(f"- LLM Provider: {rt.provider}")
    lines.append(f"- Requested Model: {rt.requested_model}")
    lines.append(f"- Actual Model: {rt.actual_model}")
    lines.append(f"- LLM Calls: {rt.calls_made}")
    lines.append(f"- Successful Calls: {rt.successful_calls}")
    lines.append(f"- Failed Calls: {rt.failed_calls}")
    lines.append(f"- Fallback Used: {'true' if rt.fallback_used else 'false'}")
    lines.append(f"- LLM Pruning: {'enabled' if rt.llm_pruning_enabled else 'disabled'}")
    lines.append(f"- LLM Pruning Calls: {rt.llm_pruning_calls}")
    lines.append(f"- Embedding Model: {rt.embedding_model}")
    lines.append(f"- Reranker Model: {rt.reranker_model}\n")

    return "\n".join(lines)


def write_context_markdown(
    bundle: ContextBundle,
    output_path: Path | str = "context.md",
) -> Path:
    """Render and write the context markdown to disk."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = generate_context_markdown(bundle)
    path.write_text(content, encoding="utf-8")
    return path
