"""transport.version_not_supported: a rejected request leaves no trace.

An agent that creates a task and only then answers VersionNotSupportedError
(-32009) is a deviation: the client is told the work was not done while it
was. The contract checks this from outside with ListTasks on the probe's
contextId. Suggested in the A2A discussion for this project.
"""

from __future__ import annotations

import uuid

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from a2a_testbed.conformance import run_sweep
from tests.oracles.sdk_agents import serve

CONTRACT = "transport.version_not_supported"


def _agent(base_url: str, *, leaky: bool, has_list: bool = True, code: int = -32009) -> Starlette:
    """A minimal A2A 1.0 agent. ``leaky`` creates a task before rejecting an
    unsupported version; its ListTasks ignores the contextId filter."""
    tasks: list[dict] = []

    async def card(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "name": "Version probe target",
                "description": "Fake agent for the side-effect check.",
                "version": "1.0.0",
                "supportedInterfaces": [
                    {
                        "url": base_url + "/rpc",
                        "protocolBinding": "JSONRPC",
                        "protocolVersion": "1.0",
                    }
                ],
                "capabilities": {},
                "defaultInputModes": ["text/plain"],
                "defaultOutputModes": ["text/plain"],
                "skills": [{"id": "s", "name": "s", "description": "s", "tags": ["s"]}],
            }
        )

    async def rpc(request: Request) -> JSONResponse:
        body = await request.json()
        rid, method = body.get("id"), body.get("method")
        if method == "SendMessage" and request.headers.get("a2a-version") == "99.0":
            if leaky:
                context = body["params"]["message"].get("contextId")
                tasks.append(
                    {
                        "id": str(uuid.uuid4()),
                        "contextId": context,
                        "status": {
                            "state": "TASK_STATE_COMPLETED",
                            "timestamp": "2026-12-27T00:00:00Z",
                        },
                    }
                )
            return JSONResponse(
                {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": "no"}}
            )
        if method == "ListTasks" and has_list:
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": {"tasks": tasks}})
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "not found"}}
        )

    return Starlette(
        routes=[
            Route("/.well-known/agent-card.json", card, methods=["GET"]),
            Route("/rpc", rpc, methods=["POST"]),
        ]
    )


async def _row(**kw):
    async with serve(lambda base: _agent(base, **kw)) as url:
        report = await run_sweep(url, push_receiver="off", only=(CONTRACT,))
    return report.rows[0]


@pytest.mark.asyncio
async def test_clean_rejection_passes():
    row = await _row(leaky=False)
    assert row.outcome == "pass" and not row.result.detail, row.result.detail


@pytest.mark.asyncio
async def test_task_created_before_rejecting_is_a_deviation():
    row = await _row(leaky=True)
    assert row.outcome == "warn", (row.outcome, row.result.detail)
    assert "had already created task" in row.result.detail


@pytest.mark.asyncio
async def test_without_list_tasks_side_effects_are_reported_as_unchecked():
    row = await _row(leaky=True, has_list=False)
    assert row.outcome == "pass", (row.outcome, row.result.detail)
    assert "side effects not checked" in row.result.detail


@pytest.mark.asyncio
async def test_wrong_code_and_side_effect_are_both_reported():
    row = await _row(leaky=True, code=-32600)
    assert row.outcome == "warn"
    assert "spec mandates -32009" in row.result.detail
    assert "had already created task" in row.result.detail
