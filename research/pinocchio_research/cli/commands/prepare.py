"""CLI command for PINOCCHIO Step 1–3 Preparation.

Supports:
    # Automatic GitHub PR Mode
    pinocchio prepare --repo OWNER/REPO --pr 123

    # Pure Manual Mode
    pinocchio prepare --patch patch.diff --repo-path ./my-repo --bug-report bug.md

    # Hybrid Mode (GitHub PR base + manual overrides)
    pinocchio prepare --repo OWNER/REPO --pr 123 --bug-report custom_bug.md
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from pinocchio_research.pipeline import prepare_context

console = Console()
logger = logging.getLogger(__name__)


def prepare_command(
    repo: Annotated[
        str | None,
        typer.Option(
            "--repo",
            "-r",
            help="GitHub repository in 'owner/repo' format or full GitHub URL.",
            show_default=False,
        ),
    ] = None,
    pr: Annotated[
        int | None,
        typer.Option(
            "--pr",
            "-p",
            help="Pull Request number to ingest and verify.",
            show_default=False,
        ),
    ] = None,
    patch: Annotated[
        Path | None,
        typer.Option(
            "--patch",
            help="Path to manual patch / unified diff file (.diff, .patch).",
            show_default=False,
        ),
    ] = None,
    repo_path: Annotated[
        Path | None,
        typer.Option(
            "--repo-path",
            help="Path to local repository directory.",
            show_default=False,
        ),
    ] = None,
    bug_report: Annotated[
        Path | None,
        typer.Option(
            "--bug-report",
            help="Path to manual bug report / issue file (.md, .txt).",
            show_default=False,
        ),
    ] = None,
    tests: Annotated[
        Path | None,
        typer.Option(
            "--tests",
            help="Path to test folder or test file.",
            show_default=False,
        ),
    ] = None,
    ci: Annotated[
        Path | None,
        typer.Option(
            "--ci",
            help="Path to custom CI configuration file (.yml, .yaml).",
            show_default=False,
        ),
    ] = None,
    history: Annotated[
        Path | None,
        typer.Option(
            "--history",
            help="Path to custom commit history / git log file.",
            show_default=False,
        ),
    ] = None,
    budget: Annotated[
        int,
        typer.Option(
            "--budget",
            "-b",
            help="Configurable token budget for the context bundle.",
        ),
    ] = 8000,
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="Output path for the generated context.md file.",
        ),
    ] = Path("context.md"),
    token: Annotated[
        str | None,
        typer.Option(
            "--token",
            "-t",
            help="GitHub personal access token (defaults to GITHUB_TOKEN env var).",
        ),
    ] = None,
    enable_llm_pruning: Annotated[
        bool,
        typer.Option(
            "--enable-llm-pruning",
            help="Enable LLM-assisted context pruning stage.",
        ),
    ] = False,
    llm_api_key: Annotated[
        str | None,
        typer.Option(
            "--llm-api-key",
            help="API key for free model provider (OpenRouter, Groq, Gemini).",
            show_default=False,
        ),
    ] = None,
    llm_model: Annotated[
        str | None,
        typer.Option(
            "--llm-model",
            help="Model identifier (e.g. meta-llama/llama-3.3-70b-instruct:free, "
            "llama-3.3-70b-versatile, gemini-2.0-flash).",
            show_default=False,
        ),
    ] = None,
    llm_base_url: Annotated[
        str | None,
        typer.Option(
            "--llm-base-url",
            help="Custom base URL for OpenAI-compatible endpoint.",
            show_default=False,
        ),
    ] = None,
    okf_dir: Annotated[
        Path | None,
        typer.Option(
            "--okf-dir",
            help="Directory to write optional OKF (Open Knowledge Format) files.",
            show_default=False,
        ),
    ] = None,
) -> None:
    """Ingest patch/PR (GitHub, Manual, Hybrid), widen scope, retrieve, and produce context.md."""
    has_github = bool(repo and pr)
    has_manual_patch = bool(patch)

    if not has_github and not has_manual_patch:
        console.print(
            "[bold red]Input Error:[/bold red] You must specify either automatic GitHub PR "
            "([cyan]--repo[/cyan] and [cyan]--pr[/cyan]) or manual patch "
            "([cyan]--patch[/cyan])."
        )
        raise typer.Exit(code=1)

    # Determine mode label
    mode_label = (
        "Hybrid Mode"
        if has_github and (patch or bug_report or repo_path or tests or ci or history)
        else ("GitHub PR Mode" if has_github else "Manual Input Mode")
    )

    header_text = (
        f"[bold cyan]PINOCCHIO[/bold cyan] — Preparing Verification Context "
        f"([yellow]{mode_label}[/yellow])\n"
    )
    if has_github:
        header_text += (
            f"[dim]Repo:[/dim] [yellow]{repo}[/yellow] | [dim]PR:[/dim] [green]#{pr}[/green] | "
        )
    elif patch:
        header_text += f"[dim]Patch:[/dim] [yellow]{patch}[/yellow] | "
    if repo_path:
        header_text += f"[dim]Repo Path:[/dim] [yellow]{repo_path}[/yellow] | "
    header_text += f"[dim]Budget:[/dim] {budget} tokens"

    console.print(Panel.fit(header_text, border_style="cyan"))

    try:
        with console.status(
            "[bold green]Normalizing inputs, widening patch scope, and retrieving evidence..."
        ):
            bundle = prepare_context(
                repo=repo,
                pr_number=pr,
                patch=patch,
                repo_path=repo_path,
                bug_report=bug_report,
                tests=tests,
                ci=ci,
                history=history,
                token_budget=budget,
                github_token=token,
                enable_llm_pruning=enable_llm_pruning,
                output_path=output,
                llm_api_key=llm_api_key,
                llm_model=llm_model,
                llm_base_url=llm_base_url,
                okf_dir=okf_dir,
            )

        # Print Execution Summary Table
        table = Table(title="Context Preparation Summary", border_style="bright_blue")
        table.add_column("Stage", style="bold cyan")
        table.add_column("Metric / Detail", style="white")

        n_files = len(bundle.ingested_pr.changed_files)
        base_short = bundle.ingested_pr.metadata.base_sha[:8]
        in_mode = bundle.ingested_pr.metadata.input_mode.capitalize()
        table.add_row(
            "1. Ingestion",
            f"Mode: [bold]{in_mode}[/bold], {n_files} changed file(s), Base SHA: {base_short}",
        )

        n_syms = len(bundle.widened_result.all_changed_symbols)
        n_callees = len(bundle.widened_result.all_callees)
        table.add_row("1. Patch Widener", f"{n_syms} symbol(s), {n_callees} callee(s)")

        chunks_before = bundle.pruning_report.chunks_before
        table.add_row(
            "2. Selective Retrieval", f"{chunks_before} chunks (Source + Tests + Config + History)"
        )

        tok_before = bundle.pruning_report.tokens_before
        tok_after = bundle.pruning_report.tokens_after
        chk_after = bundle.pruning_report.chunks_after
        prot_kept = bundle.pruning_report.protected_chunks_kept
        table.add_row(
            "3. Context Pruning",
            f"Tokens: {tok_before} -> [bold green]{tok_after}[/bold green] (Budget: {budget})\n"
            f"Chunks: {chunks_before} -> [bold green]{chk_after}[/bold green] (Keep: {prot_kept})",
        )
        table.add_row("Final Output", f"[bold underline]{output.resolve()}[/bold underline]")
        if okf_dir:
            table.add_row("OKF Output", f"[bold underline]{okf_dir.resolve()}[/bold underline]")

        console.print(table)

        # LLM Runtime Status Observability Panel
        rt = bundle.runtime_status
        if rt and rt.enabled and not rt.fallback_used:
            llm_text = (
                f"[bold green]✓ LLM: ACTIVE[/bold green]\n"
                f"  Provider: {rt.provider}\n"
                f"  Requested Model: {rt.requested_model}\n"
                f"  Actual Model: {rt.actual_model}\n"
                f"  Calls: {rt.calls_made}\n"
                f"  Fallback: false"
            )
            console.print(Panel(llm_text, title="LLM Runtime Status", border_style="green"))
        elif rt and rt.fallback_used:
            reason = rt.last_error or "API unavailable"
            llm_text = (
                f"[bold yellow]⚠ LLM: FALLBACK[/bold yellow]\n"
                f"  Reason: {reason}\n"
                f"  Provider: {rt.provider}\n"
                f"  Calls: {rt.calls_made}\n"
                f"  Fallback: deterministic"
            )
            console.print(Panel(llm_text, title="LLM Runtime Status", border_style="yellow"))
        elif rt:
            llm_text = (
                f"[dim]LLM: DISABLED[/dim]\n"
                f"  Provider: {rt.provider}\n"
                f"  Calls: {rt.calls_made}\n"
                f"  Fallback: deterministic"
            )
            console.print(Panel(llm_text, title="LLM Runtime Status", border_style="blue"))

        msg_dest = f"[underline]{output}[/underline]"
        ok_msg = f"[bold green][OK] Context generated at {msg_dest}[/bold green]"
        console.print(ok_msg)
        if okf_dir:
            okf_path = okf_dir.resolve()
            console.print(
                f"[bold cyan][OK] OKF knowledge written to "
                f"[underline]{okf_path}[/underline][/bold cyan]"
            )
        console.print("")

    except Exception as exc:
        console.print(f"[bold red]Error preparing context:[/bold red] {exc}")
        logger.exception("Context preparation failed")
        raise typer.Exit(code=1) from exc
