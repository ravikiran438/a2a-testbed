# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Transport contract: an unsupported A2A-Version is rejected.

Spec:    A2A 1.0 §3.6.2 (Versioning — Server Responsibilities), §3.3.2
Source:  docs/specification.md (LF AI & Data A2A repo)
Clause:  Agents MUST process requests using the semantics of the
         requested ``A2A-Version`` (matching Major.Minor). If the
         version is not supported by the interface, agents MUST
         return a ``VersionNotSupportedError`` (``-32009`` on the
         JSON-RPC binding, §5.4). Silently processing a request for a
         version the agent does not implement hides incompatibilities
         from clients that pinned a newer version. A2A 0.3 predates
         version negotiation, so 0.3 agents are skipped.

         A rejected request should also leave no trace: an agent that
         creates a task and only then answers -32009 tells the client
         the work was not done while doing it, so a retry duplicates
         it. The spec does not state this outright, so it is scored as
         a deviation. It is checked from outside: the probe carries a
         fresh contextId, and afterwards ListTasks must show no task in
         that context. Agents without ListTasks, or that never create
         tasks, cannot be checked this way; the result says so.
"""

from __future__ import annotations

import uuid

import httpx

from a2a_testbed.contracts.base import Contract, ContractCategory, Info
from a2a_testbed.contracts.transport._task_helpers import (
    METHOD_NOT_FOUND_CODE,
    AgentProbe,
    check_endpoint,
    error_code,
)
from a2a_testbed.transport import Transport
from a2a_testbed.transport.dialect import VERSION_HEADER

_EXPECTED_CODE = -32009
_UNSUPPORTED_VERSION = "99.0"


def make_version_not_supported_contract(transport: Transport, agent_url: str) -> Contract:
    async def verify() -> str | None:
        probe = await AgentProbe.create(transport, agent_url)
        if probe.is_legacy:
            return "skipped — A2A 0.3 agent; version negotiation was introduced in 1.0"
        context_id = f"version-probe-{uuid.uuid4().hex}"
        req = {
            "jsonrpc": "2.0",
            "id": "version-not-supported-probe",
            "method": probe.method("send"),
            "params": probe.send_params("version negotiation probe", context_id=context_id),
        }
        headers = {**probe.headers(), VERSION_HEADER: _UNSUPPORTED_VERSION}
        if not probe.is_jsonrpc:
            body = await probe.call(
                "send",
                req["params"],
                headers={VERSION_HEADER: _UNSUPPORTED_VERSION},
                timeout=10.0,
            )
        else:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(probe.rpc_url, json=req, headers=headers)
            check_endpoint(probe.rpc_url, req["method"], resp.status_code, resp.text)
            try:
                body = resp.json()
            except ValueError as exc:
                raise AssertionError(
                    f"request with A2A-Version {_UNSUPPORTED_VERSION} returned non-JSON "
                    f"(status {resp.status_code}); expected a JSON-RPC error envelope"
                ) from exc
        if isinstance(body, dict) and "result" in body and body.get("error") is None:
            raise AssertionError(
                f"agent processed a request for A2A-Version {_UNSUPPORTED_VERSION}; "
                "§3.6.2 requires VersionNotSupportedError (-32009)"
            )
        code = error_code(body)
        side_effect = await _side_effect(probe, context_id)
        if code == _EXPECTED_CODE:
            return side_effect
        message = (
            ((body or {}).get("error") or {}).get("message") if isinstance(body, dict) else None
        )
        wrong_code = (
            f"agent refused A2A-Version {_UNSUPPORTED_VERSION} (good) but with code "
            f"{code} ({message or '?'}); spec mandates {_EXPECTED_CODE} "
            "(VersionNotSupportedError)"
        )
        if side_effect and not isinstance(side_effect, Info):
            return f"{wrong_code}; {side_effect}"
        return wrong_code

    return Contract(
        id="transport.version_not_supported",
        description=(
            "Requests for an unsupported A2A-Version return "
            "VersionNotSupportedError -32009 (§3.6.2)"
        ),
        category=ContractCategory.TRANSPORT,
        verify_fn=verify,
    )


async def _side_effect(probe: AgentProbe, context_id: str) -> str | None:
    """Whether the rejected request left a task behind, seen through ListTasks.

    Returns None when no task exists in the probe's context, a deviation
    detail when one does, and an ``Info`` when side effects cannot be
    observed (no ListTasks, or ListTasks failed).
    """
    envelope = await probe.call("list", {"contextId": context_id})
    if error_code(envelope) == METHOD_NOT_FOUND_CODE:
        return Info(f"side effects not checked: agent does not implement {probe.method('list')}")
    result = envelope.get("result")
    tasks = result.get("tasks") if isinstance(result, dict) else result
    if not isinstance(tasks, list):
        return Info(f"side effects not checked: {probe.method('list')} returned no task list")
    # Filter here as well: an agent may ignore the contextId filter.
    left = [
        t
        for t in (probe.task_of(t) for t in tasks)
        if isinstance(t, dict) and t.get("contextId") == context_id
    ]
    if not left:
        return None
    return (
        f"agent rejected A2A-Version {_UNSUPPORTED_VERSION} but had already created task "
        f"{left[0].get('id')!r} for the request ({probe.method('list')}, contextId "
        f"{context_id}); a rejected request should have no side effects"
    )
