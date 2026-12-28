"""The CLI's card contracts give the verdicts recorded in the shared file.

tests/fixtures/card_verdicts.json is the single record of what every card
contract must say about each example card. The browser validator is held
to the same file by playground/src/conformance/cardVerdicts.test.ts, so a
rule changed on one side only fails one of the two tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from a2a_testbed.conformance.sweep import CARD_CONTRACT_IDS, run_card_lint
from a2a_testbed.contracts.transport.card_signature import CARD_JWKS_ENV

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "card_verdicts.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))
CASES = DATA["cases"]
# Public keys for the signed cases (tests/fixtures/make_signed_card_cases.py).
TRUSTED_JWKS = json.dumps(DATA["trustedJwks"])


def test_every_case_covers_every_card_contract():
    for case in CASES:
        assert set(case["expect"]) == set(CARD_CONTRACT_IDS), case["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
async def test_cli_verdicts_match_the_shared_file(case, tmp_path, monkeypatch):
    monkeypatch.setenv(CARD_JWKS_ENV, TRUSTED_JWKS)
    path = tmp_path / "card.json"
    path.write_text(json.dumps(case["card"]), encoding="utf-8")
    report = await run_card_lint(path)
    actual = {row.id: row.outcome for row in report.rows}
    wrong = {
        cid: {"expected": expected, "got": actual.get(cid), "detail": row_detail(report, cid)}
        for cid, expected in case["expect"].items()
        if actual.get(cid) != expected
    }
    assert not wrong, wrong


def row_detail(report, contract_id: str) -> str:
    return next((r.result.detail for r in report.rows if r.id == contract_id), "")
