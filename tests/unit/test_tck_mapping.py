"""The contract → TCK requirement mapping stays consistent with the
contract registry and with its own TCK snapshot, the generated doc is
current, and the verdict comparison classifies rows correctly."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from a2a_testbed.conformance.tck import mapping, requirements, tck_ids
from a2a_testbed.contracts.runner import transport_contracts
from a2a_testbed.transport import A2ATransport

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_contract_is_mapped_and_every_id_exists():
    contracts = {c.id for c in transport_contracts(A2ATransport(), "http://x")}
    assert set(mapping()["map"]) == contracts
    unknown = {i for ids in mapping()["map"].values() for i in ids} - set(requirements())
    assert not unknown


def test_reports_carry_the_tck_ids():
    assert tck_ids("transport.tasks_get_not_found") == ["CORE-GET-002"]
    assert tck_ids("transport.default_modes_distinct") == []


def test_generated_doc_is_current():
    doc = _load("gen_tck_mapping_doc", "scripts/gen_tck_mapping_doc.py")
    assert (ROOT / "docs/tck-mapping.md").read_text(encoding="utf-8") == doc.render(), (
        "docs/tck-mapping.md is stale: run scripts/gen_tck_mapping_doc.py"
    )


def test_comparison_classifies_each_case():
    stages = _load("external_stages", "scripts/ci/external_stages.py")
    results = {
        "results": [
            {"id": "a", "outcome": "pass", "tck": ["R1"]},
            {"id": "b", "outcome": "pass", "tck": ["R2"]},
            {"id": "c", "outcome": "fail", "tck": ["R1"], "detail": "wrong code"},
            {"id": "d", "outcome": "fail", "tck": ["R2"]},
            {"id": "e", "outcome": "skip", "tck": ["R1"]},
            {"id": "f", "outcome": "pass", "tck": ["R3"]},
            {"id": "g", "outcome": "pass", "tck": []},
        ]
    }
    tck = {
        "per_requirement": {
            "R1": {"status": "PASS"},
            "R2": {"status": "FAIL", "errors": ["bad"]},
            "R3": {"status": "SKIP"},
        }
    }
    rows = {r["contract"]: r["agreement"] for r in stages.compare(results, tck)}
    assert rows == {
        "a": "agree",
        "b": "tck-stricter",
        "c": "testbed-stricter",
        "d": "agree",
        "e": "not-compared",
        "f": "not-compared",
    }
    summary = stages.diff_summary(stages.compare(results, tck))
    assert "**2** agree" in summary and "| `c` | fail |" in summary and "wrong code" in summary
