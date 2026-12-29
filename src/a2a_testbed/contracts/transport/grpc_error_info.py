# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Transport contract: gRPC errors carry an A2A ErrorInfo and the §5.4 status.

  Spec:    A2A 1.0 §10.6 (gRPC Error Handling), §5.4 (Error Code Mappings)
  Source:  docs/specification.md (LF AI & Data A2A repo)
  Clause:  gRPC errors use google.rpc.Status. For A2A-specific errors,
           implementations MUST include a ``google.rpc.ErrorInfo`` in
           ``status.details`` with ``reason`` the A2A error type in
           UPPER_SNAKE_CASE (``TASK_NOT_FOUND``) and ``domain``
           "a2a-protocol.org". TaskNotFoundError maps to NOT_FOUND.

Probed with ``GetTask`` for an id that cannot exist; the details are read
from the ``grpc-status-details-bin`` trailer. Runs only for agents swept
over gRPC (``--binding``).
"""

from __future__ import annotations

import uuid

from a2a_testbed.contracts.base import Contract, ContractCategory
from a2a_testbed.contracts.transport._task_helpers import AgentProbe
from a2a_testbed.transport import Transport


def make_grpc_error_info_contract(transport: Transport, agent_url: str) -> Contract:
    async def verify() -> str | None:
        probe = await AgentProbe.create(transport, agent_url)
        if not probe.is_grpc:
            return f"skipped — swept over {transport.binding}; §10.6 is the gRPC error format"
        task_id = f"no-such-task-{uuid.uuid4().hex}"
        await probe.call("get", {"id": task_id}, timeout=5.0)
        meta = probe.last_grpc
        code = meta.get("code")
        where = f"GetTask({task_id!r})"
        assert code != "OK", f"{where} returned a task for an id that does not exist"
        problems: list[str] = []
        if code != "NOT_FOUND":
            problems.append(f"status {code}; TaskNotFoundError maps to NOT_FOUND (§5.4)")
        if meta.get("reason") is None:
            problems.append(
                "no google.rpc.ErrorInfo in status.details (grpc-status-details-bin); it "
                "MUST name the A2A error (reason TASK_NOT_FOUND, domain a2a-protocol.org, §10.6)"
            )
        else:
            if meta["reason"] != "TASK_NOT_FOUND":
                problems.append(f"ErrorInfo.reason {meta['reason']!r}, expected 'TASK_NOT_FOUND'")
            if meta.get("domain") != "a2a-protocol.org":
                problems.append(
                    f"ErrorInfo.domain {meta.get('domain')!r}, expected 'a2a-protocol.org'"
                )
        assert not problems, f"{where}: " + "; ".join(problems)
        return None

    return Contract(
        id="transport.grpc_error_info",
        description=(
            "gRPC errors carry an A2A google.rpc.ErrorInfo detail and the §5.4 status code"
        ),
        category=ContractCategory.TRANSPORT,
        verify_fn=verify,
    )
