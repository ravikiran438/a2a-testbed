"""The Microsoft A2A client probe cases are well formed.

The probes themselves run in .NET (probes/microsoft-a2a-client, Docker
and the microsoft-a2a-probe workflow). This keeps the case file honest
for contributors without a .NET toolchain: unique ids, a cited source,
and expectations the runner can actually check.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

CASES = Path(__file__).resolve().parents[2] / "probes" / "microsoft-a2a-client" / "cases.json"
BINDINGS = {"JSONRPC", "HTTP+JSON", "GRPC"}
EXCEPTIONS = {"InvalidOperationException", "ArgumentException", "A2AException"}


def _cases() -> list[dict]:
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


def test_ids_are_unique_and_every_case_cites_its_source():
    cases = _cases()
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
    assert all(c.get("source") for c in cases), [c["id"] for c in cases if not c.get("source")]


def test_allowed_hosts_is_always_explicit():
    """null means "any host" and [] means "none"; a missing key would read as null."""
    assert all("allowedHosts" in c for c in _cases())


@pytest.mark.parametrize("case", _cases(), ids=lambda c: c["id"])
def test_case_is_checkable(case):
    expect = case["expect"]
    assert expect["outcome"] in ("created", "throws")
    for interface in case["interfaces"]:
        assert interface["binding"] in BINDINGS
    if expect["outcome"] == "throws":
        assert expect["exception"] in EXCEPTIONS
        # A rejected card must not reach the agent: egress is stated, and
        # only a resolver's card fetch may appear in it.
        allowed = (
            [case.get("registryHost", "registry.example.test")]
            if case.get("api") == "GetAIAgentAsync"
            else []
        )
        assert expect["egressHosts"] == allowed
    else:
        assert expect.get("binding") in BINDINGS
    for binding in case.get("preferredBindings") or []:
        assert binding in BINDINGS
