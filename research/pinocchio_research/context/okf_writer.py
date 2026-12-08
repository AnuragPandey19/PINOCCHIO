"""Open Knowledge Format (OKF) writer for PINOCCHIO verification context.

Transforms the shared ContextBundle into modular, reproducible OKF-compliant
Markdown files with structured YAML frontmatter.

Never includes API keys, tokens, or secrets.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pinocchio.core.llm_client import sanitize_secrets
from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio_research.context.bundle import ContextBundle

logger = logging.getLogger(__name__)


def _escape_yaml_val(val: Any) -> str:
    """Safely format values for YAML frontmatter without multiline breaks."""
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    s = sanitize_secrets(str(val).strip().replace("\n", " "))
    special_chars = [":", "{", "}", "[", "]", ",", "&", "*", "#", "?", "|", "-", "<", ">", "=", "!"]
    # Quote string if it contains special characters
    if any(c in s for c in special_chars):
        escaped = s.replace('"', '\\"')
        return f'"{escaped}"'
    return s if s else '""'


def _build_yaml_frontmatter(
    doc_type: str,
    bundle: ContextBundle,
    extra_fields: dict[str, Any] | None = None,
) -> str:
    """Build standardized, secret-free YAML frontmatter header."""
    pr = bundle.ingested_pr
    meta = pr.metadata
    rt = bundle.runtime_status or LLMRuntimeStatus()

    if meta.repo_owner and meta.repo_name:
        repo_str = f"{meta.repo_owner}/{meta.repo_name}"
    else:
        repo_str = "local/repository"

    fields: dict[str, Any] = {
        "type": doc_type,
        "version": "1.0",
        "run_id": bundle.run_id,
        "repository": repo_str,
        "commit": meta.head_sha or "HEAD",
        "patch_hash": bundle.patch_hash or "unknown",
        "provider": rt.provider,
        "requested_model": rt.requested_model,
        "actual_model": rt.actual_model,
        "llm_enabled": rt.enabled,
        "fallback_used": rt.fallback_used,
    }

    if extra_fields:
        fields.update(extra_fields)

    lines = ["---"]
    for k, v in fields.items():
        if k == "version":
            lines.append(f'version: "{v}"')
        else:
            lines.append(f"{k}: {_escape_yaml_val(v)}")
    lines.append("---\n")
    return "\n".join(lines)


def render_patch_markdown(bundle: ContextBundle) -> str:
    """Render patch.md with YAML frontmatter."""
    pr = bundle.ingested_pr
    widened = bundle.widened_result
    understanding = bundle.understanding

    frontmatter = _build_yaml_frontmatter("PatchKnowledge", bundle)

    lines: list[str] = [frontmatter]
    lines.append("# Patch Knowledge\n")
    lines.append("Status: Available\n")

    lines.append("## Intent")
    lines.append(f"{understanding.intent}\n")

    lines.append("## Changed Behavior")
    lines.append(f"{understanding.changed_behavior}\n")

    lines.append("## Affected Symbols")
    if understanding.affected_symbols:
        for s in understanding.affected_symbols:
            lines.append(f"- `{s}`")
    else:
        lines.append("- _None identified_")
    lines.append("")

    lines.append("## Changed Files\n")
    lines.append("| File | Status | Additions | Deletions |")
    lines.append("|---|---|---|---|")
    for f in pr.changed_files:
        lines.append(f"| `{f.filename}` | {f.status} | +{f.additions} | -{f.deletions} |")
    lines.append("")

    lines.append("## Patch Diff\n")
    diff_text = pr.unified_diff.strip() or "No diff available"
    lines.append(f"```diff\n{diff_text}\n```\n")

    lines.append("## Widened Patch Context\n")
    for wf in widened.files:
        if wf.surrounding_file_context:
            lines.append(f"### Scope Context: `{wf.file_path}`\n")
            lang = "python" if wf.file_path.endswith(".py") else "text"
            lines.append(f"```{lang}\n{wf.surrounding_file_context}\n```\n")

    return "\n".join(lines)


def render_evidence_markdown(bundle: ContextBundle) -> str:
    """Render evidence.md with YAML frontmatter."""
    frontmatter = _build_yaml_frontmatter("EvidenceKnowledge", bundle)

    lines: list[str] = [frontmatter]
    lines.append("# Retrieved Evidence\n")

    if not bundle.selected_chunks:
        lines.append("Status: Not available\n")
        lines.append("_No retrieved repository evidence chunks available in current bundle._\n")
        return "\n".join(lines)

    lines.append("Status: Available\n")
    lines.append("## RRF Ranked Chunks\n")
    lines.append("| Chunk ID | Symbol | File | RRF Score | Protected | Tokens | Relevance Reason |")
    lines.append("|---|---|---|---|---|---|---|")
    for c in bundle.selected_chunks:
        prot = "Yes" if c.protected else "No"
        lines.append(
            f"| `{c.chunk_id}` | `{c.chunk.symbol}` | `{c.chunk.file}` | "
            f"{c.rrf_score:.4f} | {prot} | {c.token_count} | {c.relevance_reason} |"
        )
    lines.append("")

    lines.append("## Code Snippets\n")
    for c in bundle.selected_chunks:
        span = f"{c.chunk.file}:{c.chunk.start_line}-{c.chunk.end_line}"
        lines.append(f"### `{c.chunk_id}` ({span})\n")
        lines.append(f"**Tokens:** {c.token_count} | **Method:** {c.retrieval_method}\n")
        lang = "python" if c.chunk.file.endswith(".py") else "text"
        lines.append(f"```{lang}\n{c.chunk.content}\n```\n")

    return "\n".join(lines)


def render_tests_markdown(bundle: ContextBundle) -> str:
    """Render tests.md with YAML frontmatter."""
    pr = bundle.ingested_pr
    frontmatter = _build_yaml_frontmatter("TestsKnowledge", bundle)

    lines: list[str] = [frontmatter]
    lines.append("# Tests\n")

    # Detect test files in changed files or retrieved chunks
    test_files = [f for f in pr.changed_files if "test" in f.filename.lower()]
    test_chunks = [c for c in bundle.selected_chunks if "test" in c.chunk.file.lower()]

    if not test_files and not test_chunks and not bundle.understanding.relevant_test_keywords:
        lines.append("Status: Not available\n")
        lines.append(
            "_No test changes, test execution logs, or test fixtures detected in this PR._\n"
        )
        return "\n".join(lines)

    lines.append("Status: Available\n")

    if bundle.understanding.relevant_test_keywords:
        lines.append("## Relevant Test Identifiers\n")
        for kw in bundle.understanding.relevant_test_keywords:
            lines.append(f"- `{kw}`")
        lines.append("")

    if test_files:
        lines.append("## Changed Test Files\n")
        for tf in test_files:
            lines.append(f"### `{tf.filename}` (+{tf.additions}, -{tf.deletions})\n")
            if tf.patch_diff:
                lines.append(f"```diff\n{tf.patch_diff}\n```\n")

    if test_chunks:
        lines.append("## Retrieved Test Context\n")
        for tc in test_chunks:
            lines.append(f"### `{tc.chunk_id}` (`{tc.chunk.file}`)\n")
            lines.append(f"```{tc.chunk.file.split('.')[-1]}\n{tc.chunk.content}\n```\n")

    return "\n".join(lines)


def render_runtime_markdown(bundle: ContextBundle) -> str:
    """Render runtime.md with YAML frontmatter and provenance."""
    rt = bundle.runtime_status or LLMRuntimeStatus()
    frontmatter = _build_yaml_frontmatter("RuntimeKnowledge", bundle)

    lines: list[str] = [frontmatter]
    lines.append("# Runtime\n")
    lines.append("Status: Available\n")

    lines.append(f"- **LLM Enabled:** `{'true' if rt.enabled else 'false'}`")
    lines.append(f"- **LLM Provider:** `{rt.provider}`")
    lines.append(f"- **Requested Model:** `{rt.requested_model}`")
    lines.append(f"- **Actual Model:** `{rt.actual_model}`")
    lines.append(f"- **LLM Calls:** `{rt.calls_made}`")
    lines.append(f"- **Successful Calls:** `{rt.successful_calls}`")
    lines.append(f"- **Failed Calls:** `{rt.failed_calls}`")
    lines.append(f"- **Fallback Used:** `{'true' if rt.fallback_used else 'false'}`")
    if rt.last_error:
        lines.append(f"- **Last Error:** `{sanitize_secrets(rt.last_error)}`")
    lines.append(f"- **LLM Latency (ms):** `{rt.latency_ms:.2f}`")
    lines.append(f"- **LLM Pruning:** `{'enabled' if rt.llm_pruning_enabled else 'disabled'}`")
    lines.append(f"- **LLM Pruning Calls:** `{rt.llm_pruning_calls}`")
    lines.append(f"- **LLM Pruning Fallback:** `{'true' if rt.llm_pruning_fallback else 'false'}`")
    lines.append(f"- **Embedding Model:** `{rt.embedding_model}`")
    lines.append(f"- **Reranker Model:** `{rt.reranker_model}`")
    lines.append(f"- **Patch Hash:** `{bundle.patch_hash or rt.patch_hash or 'unknown'}`")
    lines.append(f"- **Prompt Version:** `{rt.prompt_version}`\n")

    return "\n".join(lines)


def render_history_markdown(bundle: ContextBundle) -> str:
    """Render history.md with YAML frontmatter."""
    pr = bundle.ingested_pr
    frontmatter = _build_yaml_frontmatter("HistoryKnowledge", bundle)

    lines: list[str] = [frontmatter]
    lines.append("# History\n")

    if not pr.commits:
        lines.append("Status: Not available\n")
        lines.append("_No commit history records available in the ingested PR bundle._\n")
        return "\n".join(lines)

    lines.append("Status: Available\n")
    lines.append("## Commit Timeline\n")
    lines.append("| SHA | Author | Date | Message |")
    lines.append("|---|---|---|---|")
    for c in pr.commits:
        sha_short = c.sha[:8]
        msg_clean = c.message.replace("\n", " ").replace("|", "\\|")
        lines.append(f"| `{sha_short}` | {c.author} | {c.date} | {msg_clean} |")
    lines.append("")

    return "\n".join(lines)


def render_overfitting_markdown(bundle: ContextBundle) -> str:
    """Render overfitting.md with YAML frontmatter."""
    frontmatter = _build_yaml_frontmatter("OverfittingKnowledge", bundle)
    lines: list[str] = [frontmatter]
    lines.append("# Overfitting Signals\n")

    if bundle.overfitting_report is None:
        lines.append("Status: Not available\n")
        lines.append("_No overfitting analysis was performed._\n")
        return "\n".join(lines)

    lines.append("Status: Available\n")
    rep = bundle.overfitting_report
    lines.append(f"- **Overfitting Score:** `{rep.overfitting_score:.2f}` / 1.00")
    lines.append(f"- **Summary:** {rep.summary}\n")

    if rep.signals:
        lines.append("## Detected Signals\n")
        lines.append("| Type | Severity | Snippet | Explanation |")
        lines.append("|---|---|---|---|")
        for sig in rep.signals:
            snip = sig.snippet.replace("\n", " ").replace("|", "\\|")
            lines.append(
                f"| `{sig.signal_type.value}` | {sig.severity:.2f} | `{snip}` | {sig.explanation} |"
            )
        lines.append("")
    else:
        lines.append("_No overfitting signals detected._\n")

    return "\n".join(lines)


def render_index_markdown(bundle: ContextBundle, available_files: list[tuple[str, str]]) -> str:
    """Render okf/index.md linking only to generated files that exist."""
    frontmatter = _build_yaml_frontmatter("KnowledgeIndex", bundle)

    lines: list[str] = [frontmatter]
    lines.append("# PINOCCHIO Knowledge Index\n")
    for title, filename in available_files:
        lines.append(f"- [{title}]({filename})")
    lines.append("")
    return "\n".join(lines)


def write_okf_knowledge(
    bundle: ContextBundle,
    output_dir: Path | str,
) -> dict[str, Path]:
    """Write all OKF knowledge files and index to the designated output directory.

    Returns mapping of document key to written Path.
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    written: dict[str, Path] = {}
    index_entries: list[tuple[str, str]] = []

    # 1. patch.md
    patch_path = out_dir / "patch.md"
    patch_path.write_text(render_patch_markdown(bundle), encoding="utf-8")
    written["patch"] = patch_path
    index_entries.append(("Patch", "patch.md"))

    # 2. evidence.md
    evidence_path = out_dir / "evidence.md"
    evidence_path.write_text(render_evidence_markdown(bundle), encoding="utf-8")
    written["evidence"] = evidence_path
    index_entries.append(("Evidence", "evidence.md"))

    # 3. tests.md
    tests_path = out_dir / "tests.md"
    tests_path.write_text(render_tests_markdown(bundle), encoding="utf-8")
    written["tests"] = tests_path
    index_entries.append(("Tests", "tests.md"))

    # 4. runtime.md
    runtime_path = out_dir / "runtime.md"
    runtime_path.write_text(render_runtime_markdown(bundle), encoding="utf-8")
    written["runtime"] = runtime_path
    index_entries.append(("Runtime", "runtime.md"))

    # 5. history.md
    history_path = out_dir / "history.md"
    history_path.write_text(render_history_markdown(bundle), encoding="utf-8")
    written["history"] = history_path
    index_entries.append(("History", "history.md"))

    # 6. overfitting.md (if available)
    if bundle.overfitting_report is not None:
        overfitting_path = out_dir / "overfitting.md"
        overfitting_path.write_text(render_overfitting_markdown(bundle), encoding="utf-8")
        written["overfitting"] = overfitting_path
        index_entries.append(("Overfitting", "overfitting.md"))

    # 7. index.md (must link only to files that actually exist)
    index_path = out_dir / "index.md"
    index_path.write_text(render_index_markdown(bundle, index_entries), encoding="utf-8")
    written["index"] = index_path

    logger.info(f"OKF knowledge files successfully written to {out_dir}")
    return written
