"""`a2a-testbed version` prints the installed version (it crashed with an
ImportError in every release up to 0.3.0a5)."""

from __future__ import annotations

from typer.testing import CliRunner

import a2a_testbed
from a2a_testbed.cli.main import app
from a2a_testbed.conformance.report import tool_version


def test_version_command_prints_the_installed_version():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == f"a2a-testbed {a2a_testbed.__version__}"
    assert a2a_testbed.__version__ == tool_version()
