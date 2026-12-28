# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Summaries for the Action's optional official-suite stages.

The Action can run the official A2A TCK (a2aproject/a2a-tck) against the
agent and the official MCP conformance suite (@modelcontextprotocol/
conformance) against an MCP server, next to its own sweep. This script
turns their output into what the rest of the Action produces:

    python external_stages.py tck REPORT_DIR
        Markdown summary of the TCK's reports/compatibility.json.
    python external_stages.py mcp RESULTS_DIR JUNIT_OUT
        Collect every checks.json under RESULTS_DIR, write them as JUnit
        XML to JUNIT_OUT, and print a Markdown summary.

Summaries go to stdout (the runner appends them to the job summary).
Standard library only: it runs on the runner's own Python.
"""

from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


#: Rows of a failure table in the job summary; the rest are in the JUnit file.
MAX_ROWS = 40

#: The suite names each result folder "<scenario>-<ISO timestamp>".
_RUN_SUFFIX = re.compile(r"-\d{4}-\d{2}-\d{2}T[\d-]+Z$")


def _md(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def tck_summary(report_dir: Path) -> str:
    path = report_dir / "compatibility.json"
    if not path.is_file():
        return "### A2A TCK\n\nThe TCK wrote no compatibility report; see the step log.\n"
    data = json.loads(path.read_text(encoding="utf-8"))
    summary = data.get("summary") or {}
    lines = [
        "### A2A TCK (official compatibility kit)",
        "",
        f"MUST compatibility **{summary.get('must_compatibility', '?')}**, overall "
        f"{summary.get('overall_compatibility', '?')} (automated requirements; "
        f"{len(summary.get('manual_verification_required') or [])} need manual review).",
        "",
        "| Transport | Passed | Failed | Skipped |",
        "|---|---|---|---|",
    ]
    for name, row in (data.get("per_transport") or {}).items():
        if row.get("passed") or row.get("failed"):
            lines.append(
                f"| {_md(name)} | {row.get('passed', 0)} | {row.get('failed', 0)} | "
                f"{row.get('skipped', 0)} |"
            )
    failed = [
        (rid, req)
        for rid, req in (data.get("per_requirement") or {}).items()
        if str(req.get("status")).upper() == "FAIL"
    ]
    if failed:
        lines += ["", "| Failed requirement | Level | Detail |", "|---|---|---|"]
        ordered = sorted(failed, key=lambda item: (item[1].get("level") != "MUST", item[0]))
        for rid, req in ordered[:MAX_ROWS]:
            errors = req.get("errors") or []
            detail = _md(errors[0])[:300] if errors else ""
            lines.append(f"| `{rid}` | {_md(req.get('level', ''))} | {detail} |")
        if len(failed) > MAX_ROWS:
            lines += ["", f"…and {len(failed) - MAX_ROWS} more in `tck/junitreport.xml`."]
    lines.append("")
    return "\n".join(lines)


def _mcp_checks(results_dir: Path) -> list[tuple[str, dict]]:
    found: list[tuple[str, dict]] = []
    for checks_file in sorted(results_dir.rglob("checks.json")):
        scenario = _RUN_SUFFIX.sub("", checks_file.parent.name).removeprefix("server-")
        try:
            checks = json.loads(checks_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for check in checks if isinstance(checks, list) else []:
            if isinstance(check, dict):
                found.append((scenario, check))
    return found


def mcp_junit(checks: list[tuple[str, dict]]) -> str:
    suite = ET.Element("testsuite", name="mcp-conformance")
    failures = skipped = 0
    for scenario, check in checks:
        case = ET.SubElement(
            suite,
            "testcase",
            classname=f"mcp.{scenario}",
            name=str(check.get("id") or check.get("name") or "check"),
        )
        status = str(check.get("status") or "").upper()
        message = str(check.get("errorMessage") or check.get("description") or "")
        if status == "FAILURE":
            failures += 1
            ET.SubElement(case, "failure", message=message[:500]).text = message
        elif status == "SKIPPED":
            skipped += 1
            ET.SubElement(case, "skipped", message=message[:500])
        elif status == "WARNING":
            ET.SubElement(case, "system-out").text = f"WARNING: {message}"
    suite.set("tests", str(len(checks)))
    suite.set("failures", str(failures))
    suite.set("skipped", str(skipped))
    return ET.tostring(suite, encoding="unicode") + "\n"


def mcp_summary(checks: list[tuple[str, dict]]) -> str:
    counts: dict[str, int] = {}
    for _, check in checks:
        status = str(check.get("status") or "?").upper()
        counts[status] = counts.get(status, 0) + 1
    if not checks:
        return "### MCP conformance\n\nThe suite wrote no checks; see the step log.\n"
    order = ("SUCCESS", "WARNING", "FAILURE", "SKIPPED", "INFO")
    tally = " · ".join(f"**{counts[s]}** {s.lower()}" for s in order if counts.get(s))
    lines = ["### MCP conformance (official suite)", "", tally, ""]
    bad = [(sc, c) for sc, c in checks if str(c.get("status")).upper() in ("FAILURE", "WARNING")]
    if bad:
        lines += ["| Scenario | Check | Status | Detail |", "|---|---|---|---|"]
        for scenario, check in bad[:MAX_ROWS]:
            refs = check.get("specReferences") or []
            ref = refs[0].get("url") if refs and isinstance(refs[0], dict) else ""
            detail = _md(check.get("errorMessage") or check.get("description") or "")[:300]
            if ref:
                detail += f" ([spec]({ref}))"
            lines.append(
                f"| {_md(scenario)} | `{_md(check.get('id'))}` | "
                f"{str(check.get('status')).lower()} | {detail} |"
            )
        if len(bad) > MAX_ROWS:
            lines += ["", f"…and {len(bad) - MAX_ROWS} more in `mcp.xml` (JUnit)."]
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "tck":
        sys.stdout.write(tck_summary(Path(argv[1])))
        return 0
    if len(argv) >= 3 and argv[0] == "mcp":
        checks = _mcp_checks(Path(argv[1]))
        Path(argv[2]).write_text(mcp_junit(checks), encoding="utf-8")
        sys.stdout.write(mcp_summary(checks))
        return 0
    sys.stderr.write(__doc__ or "")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
