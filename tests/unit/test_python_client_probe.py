"""The Python a2a-sdk client probe (probes/python-a2a-client) runs every
SDK-neutral client case against the locked a2a-sdk and finds it follows
A2A 1.0 §8.3.2. A failure here means the cases, the probe's request
decoding, or the SDK's interface selection changed."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "python_client_probe", ROOT / "probes/python-a2a-client/run_probe.py"
)
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


def test_every_judged_case_follows_the_spec(tmp_path, capsys):
    out = tmp_path / "report.json"
    assert asyncio.run(probe.main(["--json", str(out)])) == 0, capsys.readouterr().out
    results = {r["id"]: r for r in json.loads(out.read_text(encoding="utf-8"))["results"]}
    cases = json.loads((ROOT / "probes/client-cases.json").read_text(encoding="utf-8"))["cases"]
    assert set(results) == {c["id"] for c in cases}
    assert results["S08"]["observed"]["tenant"] == "acme"
    assert results["S12"]["observed"]["outcome"] == "refused"
    assert all(r["verdict"] in ("match", "observed") for r in results.values())


def test_a_difference_is_reported():
    case = {"id": "X", "expect": {"binding": "JSONRPC", "url": "https://a/rpc"}}
    state, diffs = probe.verdict(case, {"binding": "HTTP+JSON", "url": "https://a/rpc/"})
    assert state == "differs" and diffs == ["binding: expected 'JSONRPC', got 'HTTP+JSON'"]
