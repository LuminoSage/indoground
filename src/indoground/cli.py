"""Command line interface for IndoGround.

Every subcommand is a stub until its phase lands (see docs/BUILD_PLAN.md). A stub accepts any
arguments, prints "not implemented yet" and exits with code 2, so scripts fail loudly.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

import typer

from indoground import __version__

app = typer.Typer(
    name="indoground",
    help="Open benchmark and grounding layer for Indonesian LLM assistants.",
    no_args_is_help=True,
    add_completion=False,
)

NOT_IMPLEMENTED_EXIT_CODE = 2

# Subcommand name -> help text. Order is the order shown in --help.
STUB_COMMANDS: dict[str, str] = {
    "data": "Validate, import and summarize benchmark items.",
    "gen": "Generate model outputs for a system and mode.",
    "score": "Score a run's generations.",
    "report": "Write reports for one or more runs.",
    "urls": "Check URLs cited in a run's outputs.",
    "runs": "Pack and unpack runs.",
    "corpus": "Fetch, build and search the source corpus.",
    "answer": "Answer one question with the grounding layer.",
    "label": "Export items for manual labelling and measure agreement.",
    "site": "Build the static results site.",
}

_PASSTHROUGH = {"allow_extra_args": True, "ignore_unknown_options": True}


def _make_stub(name: str) -> Callable[[typer.Context], None]:
    def stub(ctx: typer.Context) -> None:
        typer.echo(f"indoground {name}: not implemented yet", err=True)
        raise typer.Exit(code=NOT_IMPLEMENTED_EXIT_CODE)

    stub.__name__ = f"{name}_stub"
    return stub


for _name, _help in STUB_COMMANDS.items():
    app.command(name=_name, help=_help, context_settings=_PASSTHROUGH)(_make_stub(_name))


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"indoground {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Open benchmark and grounding layer for Indonesian LLM assistants."""
