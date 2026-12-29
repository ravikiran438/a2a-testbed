"""Every contract against a matrix of a2a-sdk agents with a known answer.

Each cell is a real a2a-sdk server: A2A 1.0, 0.3, or both on one endpoint
("dual"), crossed with a Task agent (streaming and push notifications on)
and a Message-only agent (no Tasks, neither capability). Each serves
JSON-RPC at a non-default path its card advertises and answers 404
everywhere else, so a client that ignores the card cannot pass by
accident.

The expected result of every contract is spelled out: everything passes
except the skips listed per cell, each of which is a rule that does not
apply to that agent, and the known a2a-sdk deviations in
EXPECTED_DEVIATIONS. A new skip, a deviation or a failure here is a
change in the tool's behavior and needs a deliberate update.
"""

from __future__ import annotations

import pytest

from a2a_testbed.conformance import run_sweep
from a2a_testbed.contracts.runner import JSONRPC_ONLY, SSE_ONLY
from a2a_testbed.contracts.transport.card_signature import CARD_JWKS_ENV
from tests.oracles.sdk_agents import ORACLE_JWKS, build_sdk_agent, serve

#: The "must refuse" side of a capability: does not apply when the agent
#: advertises the capability.
NEGATIVE_CAPABILITY = {
    "transport.streaming_capability_consistency",
    "transport.push_notifications_capability_consistency",
    "transport.subscribe_capability_required",
}

#: Rules that need a Task, streaming or push notifications: do not apply
#: to a Message-only agent that advertises neither capability.
NEEDS_TASKS_STREAMING_OR_PUSH = {
    "transport.task_id_uuid_format",
    "transport.task_status_state_enum",
    "transport.task_status_timestamp_present",
    "transport.task_history_shape",
    "transport.task_artifacts_shape",
    "transport.task_context_id_echoed",
    "transport.tasks_get_returns_task",
    "transport.tasks_cancel_sets_canceled",
    "transport.tasks_list_sorted_desc",
    "transport.streaming_response_content_type",
    "transport.streaming_jsonrpc_framing",
    "transport.streaming_first_event_is_task",
    "transport.streaming_event_kinds",
    "transport.streaming_status_update_shape",
    "transport.streaming_artifact_update_shape",
    "transport.streaming_task_id_consistency",
    "transport.streaming_terminal_state_closes",
    "transport.subscribe_returns_stream",
    "transport.subscribe_replays_state",
    "transport.subscribe_not_found",
    "transport.push_set_persists",
    "transport.push_get_returns_config",
    "transport.push_list_returns_all",
    "transport.push_delete_removes",
    "transport.push_set_task_not_found",
    "transport.push_get_task_not_found",
    "transport.push_fires_on_completion",
}

#: 1.0 rules with no 0.3 counterpart.
ONLY_IN_1_0 = {
    "transport.agent_card_protocol_version_format",
    "transport.version_not_supported",
    "transport.error_data_atype",
}


#: Known a2a-sdk deviations, by cell version. The dual-version server
#: signs the 1.0 card, then adds the 0.3 top-level url,
#: preferredTransport and protocolVersion when it serves it, so the
#: signature does not cover them (the SDK's own verifier only accepts the
#: card because its proto parser drops unknown fields).
EXPECTED_DEVIATIONS = {
    "dual": {"transport.agent_card_signature_verifies": "added after signing"},
}


#: Binding-specific rules (§9, §11, §10): skip under the other bindings.
REST_ONLY = {"transport.rest_error_info", "transport.rest_content_type"}
GRPC_ONLY = {"transport.grpc_error_info"}

#: Known a2a-sdk failures, by binding. The SDK's gRPC handler never
#: validates the A2A-Version metadata (its JSON-RPC and REST dispatchers
#: do), so a request for version 99.0 is processed instead of refused with
#: VersionNotSupportedError (§3.6.2).
EXPECTED_FAILURES = {
    "GRPC": {"transport.version_not_supported": "processed a request for A2A-Version 99.0"},
}


def expected_skips(version: str, kind: str, binding: str = "JSONRPC") -> set[str]:
    skips = set(NEGATIVE_CAPABILITY if kind == "task" else NEEDS_TASKS_STREAMING_OR_PUSH)
    if binding != "JSONRPC":
        skips |= JSONRPC_ONLY
    if binding != "HTTP+JSON":
        skips |= REST_ONLY
    if binding != "GRPC":
        skips |= GRPC_ONLY
    else:
        skips |= SSE_ONLY
    if version == "0.3":
        skips |= ONLY_IN_1_0
        # The 0.3 oracle serves its card unsigned; 1.0 and dual cards are
        # signed with the a2a-sdk signer and must verify.
        skips.add("transport.agent_card_signature_verifies")
        skips.add("transport.tasks_list_sorted_desc")  # 0.3 has no ListTasks
    return skips


# Paths are varied on purpose; none is the /a2a/v1/ fallback. The
# HTTP+JSON cells serve the a2a-sdk's REST routes (§11) and are picked by
# --binding auto because their card offers only that interface.
CELLS = [
    ("1.0", "task", "/rpc", "JSONRPC"),
    ("1.0", "message", "/", "JSONRPC"),
    ("0.3", "task", "/a2a", "JSONRPC"),
    ("0.3", "message", "/rpc", "JSONRPC"),
    ("dual", "task", "/a2a", "JSONRPC"),
    ("dual", "message", "/jsonrpc", "JSONRPC"),
    ("1.0", "task", "/api", "HTTP+JSON"),
    ("1.0", "message", "/v1", "HTTP+JSON"),
    ("1.0", "task", "", "GRPC"),
    ("1.0", "message", "", "GRPC"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("version, kind, path, binding", CELLS, ids=[" ".join(c) for c in CELLS])
async def test_every_contract_has_the_expected_result(version, kind, path, binding, monkeypatch):
    if binding == "GRPC":
        pytest.importorskip("grpc", reason="gRPC cells need the grpc extra")
    monkeypatch.setenv(CARD_JWKS_ENV, ORACLE_JWKS)
    async with serve(
        lambda base: build_sdk_agent(base, version, rpc_path=path, kind=kind, binding=binding)
    ) as url:
        report = await run_sweep(url, push_receiver="local")

    if binding == "GRPC":
        assert report.rpc_url.startswith("http://127.0.0.1:")  # its own port
    else:
        assert report.rpc_url.rstrip("/") == (url + path).rstrip("/")
    assert "from the AgentCard" in report.rpc_endpoint
    assert report.protocol_version == ("0.3" if version == "0.3" else "1.0")
    assert report.binding == binding

    skips = expected_skips(version, kind, binding)
    deviations = EXPECTED_DEVIATIONS.get(version, {})
    failures = EXPECTED_FAILURES.get(binding, {})

    def expected(row) -> bool:
        if row.id in failures:
            return row.outcome == "fail" and failures[row.id] in row.result.detail
        if row.id in deviations:
            return row.outcome == "warn" and deviations[row.id] in row.result.detail
        return row.outcome == ("skip" if row.id in skips else "pass")

    unexpected = {
        row.id: (row.outcome, row.result.detail) for row in report.rows if not expected(row)
    }
    assert not unexpected, unexpected
    assert report.exit_code == (1 if failures else 0)


@pytest.mark.asyncio
async def test_the_matrix_agents_reject_every_other_path():
    """The cells above prove nothing unless a wrong path really fails."""
    async with serve(lambda base: build_sdk_agent(base, "1.0", rpc_path="/rpc")) as url:
        report = await run_sweep(
            url, rpc_url=url + "/a2a/v1/", only=("transport.jsonrpc_envelope",)
        )
    assert report.rows[0].outcome == "fail", report.rows[0].result.detail
