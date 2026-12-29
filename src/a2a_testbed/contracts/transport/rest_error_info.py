# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Transport contract: HTTP+JSON errors are google.rpc.Status with ErrorInfo.

  Spec:    A2A 1.0 §11.6 (HTTP+JSON Error Handling), §5.4 (Error Code Mappings)
  Source:  docs/specification.md (LF AI & Data A2A repo)
  Clause:  HTTP error responses use the google.rpc.Status JSON form; the
           error code is the HTTP status and ``error.code``. Because several
           A2A errors share one HTTP status, implementations MUST include a
           ``google.rpc.ErrorInfo`` detail with ``reason`` set to the A2A
           error type (``TASK_NOT_FOUND``, ...) and ``domain``
           "a2a-protocol.org". TaskNotFoundError maps to 404 Not Found.

Probed with ``GET /tasks/{id}`` for an id that cannot exist. Runs only
for agents swept over HTTP+JSON (``--binding``).
"""

from __future__ import annotations

import json
import uuid

from a2a_testbed.contracts.base import Contract, ContractCategory
from a2a_testbed.contracts.transport import _rest
from a2a_testbed.contracts.transport._task_helpers import AgentProbe
from a2a_testbed.transport import Transport


def make_rest_error_info_contract(transport: Transport, agent_url: str) -> Contract:
    async def verify() -> str | None:
        probe = await AgentProbe.create(transport, agent_url)
        if not probe.is_rest:
            return f"skipped — swept over {transport.binding}; §11.6 is the HTTP+JSON error format"
        task_id = f"no-such-task-{uuid.uuid4().hex}"
        await probe.call("get", {"id": task_id}, timeout=5.0)
        http = probe.last_http
        status = http.get("status")
        where = f"GET /tasks/{task_id}"
        assert not (200 <= int(status or 0) < 300), (
            f"{where} answered HTTP {status} for a task that does not exist"
        )
        try:
            body = json.loads(http.get("body") or "")
        except json.JSONDecodeError:
            body = None
        assert _rest.is_status_body(body), (
            f"{where} answered HTTP {status} without a google.rpc.Status body "
            '({"error": {"code", "message", "details"}}, §11.6)'
        )
        problems: list[str] = []
        if status != 404:
            problems.append(f"HTTP {status}; TaskNotFoundError maps to 404 Not Found (§5.4)")
        if body["error"]["code"] != status:
            problems.append(
                f"error.code {body['error']['code']} differs from the HTTP status {status} (§11.6)"
            )
        info = _rest.error_info(body)
        if info is None:
            problems.append(
                "no google.rpc.ErrorInfo in error.details; it MUST name the A2A error "
                "(reason TASK_NOT_FOUND, domain a2a-protocol.org, §11.6)"
            )
        else:
            if info.get("reason") != "TASK_NOT_FOUND":
                problems.append(
                    f"ErrorInfo.reason {info.get('reason')!r}, expected 'TASK_NOT_FOUND'"
                )
            if info.get("domain") != _rest.A2A_DOMAIN:
                problems.append(
                    f"ErrorInfo.domain {info.get('domain')!r}, expected 'a2a-protocol.org'"
                )
        assert not problems, f"{where}: " + "; ".join(problems)
        return None

    return Contract(
        id="transport.rest_error_info",
        description=(
            "HTTP+JSON errors are google.rpc.Status with an A2A ErrorInfo detail and "
            "the §5.4 HTTP status"
        ),
        category=ContractCategory.TRANSPORT,
        verify_fn=verify,
    )
