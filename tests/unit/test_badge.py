"""The shields.io endpoint badge: one message and color per CI verdict,
and the CLI writes it for -o *.badge.json and --format badge."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from a2a_testbed.cli.main import app
from a2a_testbed.conformance.baseline import BaselineEntry, BaselineReview
from a2a_testbed.conformance.report import SweepReport, badge, format_for_path
from a2a_testbed.contracts.base import ContractResult, ContractStatus

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _report(*rows: tuple[str, bool, str], **kw) -> SweepReport:
    results = [ContractResult(cid, passed, detail) for cid, passed, detail in rows]
    kw.setdefault("protocol_version", "1.0")
    return SweepReport("agent", results, **kw)


CLEAN = ("a", True, "")
SKIP = ("s", True, "skipped — not advertised")
WARN = ("w", True, "a deviation")
FAIL = ("f", False, "wrong")


@pytest.mark.parametrize(
    ("report", "message", "color"),
    [
        (_report(CLEAN, SKIP), "1/1", "brightgreen"),
        (_report(CLEAN, WARN, SKIP), "2/2, 1 deviation", "yellowgreen"),
        (_report(CLEAN, FAIL), "1 failing (1/2 passed)", "red"),
        (_report(CLEAN, WARN, strict=True), "1 failing (1/2 passed)", "red"),
        (
            _report(
                CLEAN,
                FAIL,
                review=BaselineReview(accepted={"f": BaselineEntry("f", "tracked upstream")}),
            ),
            "1/2, 1 accepted",
            "yellow",
        ),
    ],
)
def test_message_and_color_follow_the_verdict(report, message, color):
    assert badge(report) == {
        "schemaVersion": 1,
        "label": "A2A 1.0",
        "message": message,
        "color": color,
    }


def test_unanswered_checks_turn_the_badge_grey():
    error = ContractResult("e", False, "timed out", status=ContractStatus.ERROR)
    report = SweepReport("agent", [ContractResult(*CLEAN), error], protocol_version="0.3")
    assert badge(report) == {
        "schemaVersion": 1,
        "label": "A2A 0.3",
        "message": "1/2, 1 unanswered",
        "color": "lightgrey",
    }


def test_badge_extension_wins_over_json():
    assert format_for_path(Path("out/A2A.Badge.JSON")) == "badge"
    assert format_for_path(Path("out/results.json")) == "json"


def test_lint_card_writes_the_badge(tmp_path):
    cases = json.loads((FIXTURES / "card_verdicts.json").read_text(encoding="utf-8"))["cases"]
    card = tmp_path / "card.json"
    card.write_text(json.dumps(cases[0]["card"]), encoding="utf-8")
    out = tmp_path / "a2a.badge.json"
    result = CliRunner().invoke(
        app, ["lint-card", str(card), "-o", str(out), "--no-step-summary", "-f", "badge"]
    )
    assert result.exit_code == 0, result.output
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["label"] == "A2A card" and written["color"] == "brightgreen"
    assert json.loads(result.stdout) == written
