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
    python external_stages.py diff RESULTS_JSON TCK_DIR
        Compare a2a-testbed's verdicts (results.json, whose rows name the
        TCK requirements each contract covers) with the TCK's verdicts on
        those requirements, and print where they disagree.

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


_TCK_PASS, _TCK_FAIL = "PASS", "FAIL"


def compare(results: dict, compatibility: dict) -> list[dict]:
    """One row per contract that maps to TCK requirements.

    ``agreement`` is "agree", "tck-stricter" (the contract passed, a
    mapped requirement failed), "testbed-stricter" (the contract failed,
    every mapped requirement that ran passed) or "not-compared" (the
    contract was skipped or unanswered, or no mapped requirement ran).
    """
    statuses = {
        rid: str(req.get("status", "")).upper()
        for rid, req in (compatibility.get("per_requirement") or {}).items()
    }
    errors = {
        rid: (req.get("errors") or [""])[0]
        for rid, req in (compatibility.get("per_requirement") or {}).items()
    }
    rows = []
    for result in results.get("results") or []:
        ids = result.get("tck") or []
        if not ids:
            continue
        ran = {rid: statuses[rid] for rid in ids if statuses.get(rid) in (_TCK_PASS, _TCK_FAIL)}
        ours = result.get("outcome")
        if ours in ("skip", "error") or not ran:
            agreement = "not-compared"
        elif ours in ("pass", "warn"):
            agreement = "tck-stricter" if _TCK_FAIL in ran.values() else "agree"
        else:  # fail, or accepted by the baseline
            agreement = "agree" if _TCK_FAIL in ran.values() else "testbed-stricter"
        rows.append(
            {
                "contract": result.get("id"),
                "ours": ours,
                "detail": result.get("detail") or "",
                "tck": {rid: statuses.get(rid, "NOT_RUN") for rid in ids},
                "tck_error": next((errors[r] for r, s in ran.items() if s == _TCK_FAIL), ""),
                "agreement": agreement,
            }
        )
    return rows


def diff_summary(rows: list[dict]) -> str:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["agreement"]] = counts.get(row["agreement"], 0) + 1
    lines = [
        "### a2a-testbed vs. the A2A TCK",
        "",
        f"Of {len(rows)} contracts that map to TCK requirements: "
        f"**{counts.get('agree', 0)}** agree, **{counts.get('tck-stricter', 0)}** where only "
        f"the TCK fails, **{counts.get('testbed-stricter', 0)}** where only a2a-testbed fails, "
        f"{counts.get('not-compared', 0)} not compared (skipped, unanswered, or the TCK did "
        "not run the requirement).",
        "",
    ]
    disagreements = [r for r in rows if r["agreement"] in ("tck-stricter", "testbed-stricter")]
    if disagreements:
        lines += ["| Contract | a2a-testbed | TCK | Detail |", "|---|---|---|---|"]
        for r in disagreements[:MAX_ROWS]:
            tck = ", ".join(f"`{rid}` {s.lower()}" for rid, s in r["tck"].items())
            detail = r["detail"] if r["agreement"] == "testbed-stricter" else r["tck_error"]
            lines.append(f"| `{_md(r['contract'])}` | {r['ours']} | {tck} | {_md(detail)[:300]} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "tck":
        sys.stdout.write(tck_summary(Path(argv[1])))
        return 0
    if len(argv) >= 3 and argv[0] == "diff":
        results = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        compat_path = Path(argv[2]) / "compatibility.json"
        if not compat_path.is_file():
            return 0
        rows = compare(results, json.loads(compat_path.read_text(encoding="utf-8")))
        (Path(argv[2]) / "diff.json").write_text(
            json.dumps(rows, indent=2) + "\n", encoding="utf-8"
        )
        sys.stdout.write(diff_summary(rows))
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
