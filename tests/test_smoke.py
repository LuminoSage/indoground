"""Smoke tests: the package imports and the CLI is wired up."""

from __future__ import annotations

import subprocess
import sys

import pytest
from typer.testing import CliRunner

import indoground
from indoground.cli import NOT_IMPLEMENTED_EXIT_CODE, STUB_COMMANDS, app

EXPECTED_COMMANDS = [
    "data",
    "gen",
    "sanity",
    "score",
    "report",
    "urls",
    "runs",
    "corpus",
    "answer",
    "label",
    "site",
]
# `data` landed in phase 1, `gen` and `runs` in phase 2, `score`, `report` and `urls` in
# phase 3, `sanity` in phase 4, `corpus` in phase 5; the rest are stubs until their phase.
IMPLEMENTED = {"data", "gen", "runs", "score", "report", "urls", "sanity", "corpus", "answer"}
EXPECTED_STUBS = [name for name in EXPECTED_COMMANDS if name not in IMPLEMENTED]

runner = CliRunner()


def test_package_has_version() -> None:
    assert indoground.__version__ == "0.1.0"


def test_stub_registry_matches_build_plan() -> None:
    assert list(STUB_COMMANDS) == EXPECTED_STUBS


def test_help_lists_every_subcommand() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in EXPECTED_COMMANDS:
        assert name in result.output


def test_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output


@pytest.mark.parametrize("name", EXPECTED_STUBS)
def test_stub_exits_2_with_message(name: str) -> None:
    result = runner.invoke(app, [name])
    assert result.exit_code == NOT_IMPLEMENTED_EXIT_CODE == 2
    assert "not implemented yet" in result.output


def test_stub_accepts_subcommands_and_options() -> None:
    result = runner.invoke(app, ["site", "build", "--force"])
    assert result.exit_code == 2
    assert "not implemented yet" in result.output


def test_runs_group_lists_its_commands() -> None:
    result = runner.invoke(app, ["runs", "--help"])
    assert result.exit_code == 0
    assert "pack" in result.output and "unpack" in result.output


def test_data_group_lists_its_commands() -> None:
    result = runner.invoke(app, ["data", "--help"])
    assert result.exit_code == 0
    for name in ("validate", "stats", "import-seed", "generate"):
        assert name in result.output


def test_python_dash_m_help() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "indoground", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "gen" in proc.stdout
