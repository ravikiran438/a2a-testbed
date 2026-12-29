# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Transport contract: HTTP+JSON responses use application/a2a+json.

  Spec:    A2A 1.0 §11.1 (HTTP+JSON Protocol Requirements)
  Source:  docs/specification.md (LF AI & Data A2A repo)
  Clause:  Content-Type ``application/a2a+json`` SHOULD be used for
           requests and responses; payloads are JSON objects structurally
           equivalent to the Protocol Buffer definitions (§11.4).

A JSON response under plain ``application/json`` is a deviation; a
response that is not JSON at all fails. Runs only for agents swept over
HTTP+JSON (``--binding``).
"""

from __future__ import annotations

from a2a_testbed.contracts.base import Contract, ContractCategory
from a2a_testbed.contracts.transport import _rest
from a2a_testbed.contracts.transport._task_helpers import AgentProbe
from a2a_testbed.transport import Transport


def make_rest_content_type_contract(transport: Transport, agent_url: str) -> Contract:
    async def verify() -> str | None:
        probe = await AgentProbe.create(transport, agent_url)
        if not probe.is_rest:
            return f"skipped — swept over {transport.binding}; §11.1 is the HTTP+JSON media type"
        envelope = await probe.call("send", probe.send_params("content-type probe"), timeout=10.0)
        http = probe.last_http
        ctype = str(http.get("contentType") or "").split(";")[0].strip().lower()
        assert "result" in envelope, (
            f"POST /message:send answered HTTP {http.get('status')}; cannot check the "
            "media type of a successful response"
        )
        if ctype == _rest.A2A_JSON:
            return None
        assert ctype == "application/json" or ctype.endswith("+json"), (
            f"POST /message:send answered with Content-Type {ctype or 'none'!r}; "
            "HTTP+JSON responses are JSON (§11.4)"
        )
        return (
            f"POST /message:send answered with Content-Type {ctype!r}; "
            f"{_rest.A2A_JSON} SHOULD be used (§11.1)"
        )

    return Contract(
        id="transport.rest_content_type",
        description="HTTP+JSON responses use the application/a2a+json media type (§11.1)",
        category=ContractCategory.TRANSPORT,
        verify_fn=verify,
    )
