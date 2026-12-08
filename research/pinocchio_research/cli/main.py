"""The PINOCCHIO command line.

Owner: Pankaj (`cli/`).

Phase 0 provides the application object and `--version` only. The real commands
arrive with the phases that give them something to do: `dataset` in Phase 1,
`index` in Phase 2, `eval` and `plot` in Phase 3, `check` in Phase 5, `sweep` in
Phase 7 (`Phases.md`). Adding a command that prints "not implemented" would be
building a later phase's feature, which `Rules.md` R1.1 forbids.

Output style is specified in `Design.md` §3 and is implemented when there is a
verdict to render, not before.
"""

from __future__ import annotations

import typer
from rich.console import Console

from pinocchio import __version__
from pinocchio_research.cli.commands.prepare import prepare_command

app = typer.Typer(
    name="pinocchio",
    help="Budget-aware verification of AI-generated code patches.",
    add_completion=False,
    no_args_is_help=True,
)

# Register subcommands
app.command(
    name="prepare",
    help="Ingest a GitHub PR, widen patch scope, retrieve evidence, and produce context.md.",
)(prepare_command)

# `stderr=False` deliberately: version output is data a script may consume.
# Logging goes to stderr (see common/logging.py); results go to stdout.
console = Console()


def _print_version(value: bool) -> None:
    """Print the version and exit.

    A callback rather than a command because `--version` must work without a
    subcommand, and `no_args_is_help` would otherwise swallow it.
    """
    if value:
        console.print(f"pinocchio {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(  # noqa: ARG001 — consumed by the callback below
        False,
        "--version",
        "-V",
        help="Show the version and exit.",
        callback=_print_version,
        is_eager=True,
    ),
) -> None:
    """Budget-aware verification of AI-generated code patches."""


if __name__ == "__main__":
    app()
