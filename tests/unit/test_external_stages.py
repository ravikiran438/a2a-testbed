"""The Action's official-suite stages: the A2A TCK's compatibility report
becomes a job-summary section, and the MCP suite's checks.json files
become JUnit plus a summary (scripts/ci/external_stages.py)."""

from __future__ import annotations

import importlib.util
import json
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci/external_stages.py"
_spec = importlib.util.spec_from_file_location("external_stages", SCRIPT)
stages = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stages)


def test_tck_summary_lists_failed_requirements_must_first(tmp_path):
    (tmp_path / "compatibility.json").write_text(
        json.dumps(
            {
                "summary": {
                    "must_compatibility": "90.0%",
                    "overall_compatibility": "80.0%",
                    "manual_verification_required": ["CARD-SIGN-001"],
                },
                "per_transport": {
                    "jsonrpc": {"passed": 9, "failed": 1, "skipped": 2},
                    "grpc": {"passed": 0, "failed": 0, "skipped": 5},
                },
                "per_requirement": {
                    "CORE-B": {"level": "SHOULD", "status": "FAIL", "errors": ["late"]},
                    "CORE-A": {"level": "MUST", "status": "FAIL", "errors": ["wrong | code"]},
                    "CORE-C": {"level": "MUST", "status": "PASS", "errors": []},
                },
            }
        ),
        encoding="utf-8",
    )
    text = stages.tck_summary(tmp_path)
    assert "MUST compatibility **90.0%**" in text and "1 need manual review" in text
    assert "| jsonrpc | 9 | 1 | 2 |" in text and "grpc" not in text  # untested transport
    assert text.index("`CORE-A`") < text.index("`CORE-B`")
    assert "wrong \\| code" in text and "CORE-C" not in text


def test_tck_without_a_report_says_so(tmp_path):
    assert "no compatibility report" in stages.tck_summary(tmp_path)


def test_mcp_checks_become_junit_and_a_summary(tmp_path):
    run = tmp_path / "server-tools-2026-12-28T15-05-41-207Z"
    run.mkdir()
    (run / "checks.json").write_text(
        json.dumps(
            [
                {"id": "tools-list", "status": "SUCCESS"},
                {
                    "id": "tools-call",
                    "status": "FAILURE",
                    "errorMessage": "bad result",
                    "specReferences": [{"id": "x", "url": "https://spec.example/tools"}],
                },
                {"id": "tools-hint", "status": "WARNING", "errorMessage": "no hint"},
                {"id": "tools-skip", "status": "SKIPPED"},
            ]
        ),
        encoding="utf-8",
    )
    checks = stages._mcp_checks(tmp_path)
    suite = ET.fromstring(stages.mcp_junit(checks))
    assert suite.attrib == {
        "name": "mcp-conformance",
        "tests": "4",
        "failures": "1",
        "skipped": "1",
    }
    assert {c.get("classname") for c in suite} == {"mcp.tools"}
    summary = stages.mcp_summary(checks)
    assert "**1** success · **1** warning · **1** failure · **1** skipped" in summary
    assert (
        "| tools | `tools-call` | failure | bad result ([spec](https://spec.example/tools)) |"
        in summary
    )
    assert "`tools-hint`" in summary and "`tools-list`" not in summary


def test_main_rejects_unknown_commands(capsys):
    assert stages.main(["nope"]) == 2
