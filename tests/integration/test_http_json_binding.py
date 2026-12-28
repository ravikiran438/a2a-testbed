"""The HTTP+JSON binding (A2A 1.0 §11): picking the binding, building
REST requests, mapping errors back to A2A codes, and the two REST-only
contracts against agents that break them. The a2a-sdk's own REST server
is covered by the oracle matrix."""

from __future__ import annotations

import uuid

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route

from a2a_testbed.conformance import run_sweep
from a2a_testbed.contracts.transport import _rest
from a2a_testbed.transport import dialect as d
from a2a_testbed.transport.endpoint import HTTP_JSON, JSONRPC, choose_binding
from tests.oracles.sdk_agents import serve


def _card(base: str, *interfaces: tuple[str, str]) -> dict:
    return {
        "name": "REST fixture",
        "description": "HTTP+JSON binding test agent",
        "version": "1.0.0",
        "supportedInterfaces": [
            {"url": base + path, "protocolBinding": binding, "protocolVersion": "1.0"}
            for binding, path in interfaces
        ],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [{"id": "echo", "name": "Echo", "description": "Echo.", "tags": ["echo"]}],
    }


# -- choosing the binding ----------------------------------------------------


def test_auto_prefers_jsonrpc_then_http_json():
    both = _card("https://a.example", (HTTP_JSON, "/rest"), (JSONRPC, "/rpc"))
    rest_only = _card("https://a.example", (HTTP_JSON, "/rest"))
    assert choose_binding(both, d.Dialect.V1_0) == JSONRPC
    assert choose_binding(rest_only, d.Dialect.V1_0) == HTTP_JSON
    assert choose_binding(rest_only, d.Dialect.V0_3) == JSONRPC  # 0.3: JSON-RPC only
    assert choose_binding(both, d.Dialect.V1_0, HTTP_JSON) == HTTP_JSON


# -- requests and error mapping ---------------------------------------------


def test_requests_follow_the_proto_http_rules():
    verb, url, body, query = _rest.build_request(
        "https://a.example/api/",
        "list",
        {"contextId": "c 1", "pageSize": 5, "includeArtifacts": True},
    )
    assert (verb, url, body) == ("GET", "https://a.example/api/tasks", None)
    assert query == {"contextId": "c 1", "pageSize": "5", "includeArtifacts": "true"}
    verb, url, body, _ = _rest.build_request(
        "https://a.example", "push_set", {"taskId": "t/1", "url": "https://hook"}
    )
    assert (verb, url, body) == (
        "POST",
        "https://a.example/tasks/t%2F1/pushNotificationConfigs",
        {"url": "https://hook"},
    )
    verb, url, _, _ = _rest.build_request(
        "https://a.example", "push_delete", {"taskId": "t", "id": "p"}
    )
    assert (verb, url) == ("DELETE", "https://a.example/tasks/t/pushNotificationConfigs/p")


def _status(code: int, reason: str | None) -> str:
    details = (
        []
        if reason is None
        else [{"@type": _rest.ERROR_INFO_TYPE, "reason": reason, "domain": _rest.A2A_DOMAIN}]
    )
    import json

    return json.dumps({"error": {"code": code, "message": "x", "details": details}})


@pytest.mark.parametrize(
    ("op", "status", "text", "code"),
    [
        ("get", 404, _status(404, "TASK_NOT_FOUND"), -32001),
        ("cancel", 400, _status(400, "TASK_NOT_CANCELABLE"), -32002),
        ("push_set", 400, _status(400, "PUSH_NOTIFICATION_NOT_SUPPORTED"), -32003),
        ("send", 400, _status(400, "VERSION_NOT_SUPPORTED"), -32009),
        ("get", 404, _status(404, None), -32001),  # Status without ErrorInfo
        ("list", 404, "Not Found", -32601),  # route not served
        ("send", 400, _status(400, None), -32602),
    ],
)
def test_errors_map_to_a2a_codes(op, status, text, code):
    assert _rest.to_envelope(op, status, text)["error"]["code"] == code


def test_missing_send_route_is_a_missing_endpoint():
    with pytest.raises(_rest.RouteMissing):
        _rest.to_envelope("send", 404, "Not Found")


# -- REST-only contracts against agents that break them ---------------------


def _rest_agent(*, error_info: bool, content_type: str):
    def factory(base: str) -> Starlette:
        async def card(_r: Request) -> JSONResponse:
            return JSONResponse(_card(base, (HTTP_JSON, "/rest")))

        async def send(_r: Request) -> JSONResponse:
            message = {
                "message": {
                    "messageId": uuid.uuid4().hex,
                    "role": "ROLE_AGENT",
                    "parts": [{"text": "ok"}],
                }
            }
            return JSONResponse(message, media_type=content_type)

        async def get_task(_r: Request) -> JSONResponse:
            details = (
                [
                    {
                        "@type": _rest.ERROR_INFO_TYPE,
                        "reason": "TASK_NOT_FOUND",
                        "domain": _rest.A2A_DOMAIN,
                    }
                ]
                if error_info
                else []
            )
            return JSONResponse(
                {"error": {"code": 404, "message": "no such task", "details": details}},
                status_code=404,
                media_type=content_type,
            )

        async def missing(_r: Request) -> PlainTextResponse:
            return PlainTextResponse("Not Found", status_code=404)

        return Starlette(
            routes=[
                Route("/.well-known/agent-card.json", card),
                Route("/rest/message:send", send, methods=["POST"]),
                Route("/rest/tasks/{id}", get_task),
                Route("/{path:path}", missing, methods=["GET", "POST", "DELETE"]),
            ]
        )

    return factory


async def _rows(factory, only):
    async with serve(factory) as url:
        report = await run_sweep(url, push_receiver="off", only=only)
    assert report.binding == HTTP_JSON
    return {row.id: row for row in report.rows}


@pytest.mark.asyncio
async def test_conformant_rest_errors_and_media_type_pass():
    rows = await _rows(
        _rest_agent(error_info=True, content_type=_rest.A2A_JSON),
        (
            "transport.rest_error_info",
            "transport.rest_content_type",
            "transport.tasks_get_not_found",
        ),
    )
    assert {i: r.outcome for i, r in rows.items()} == {
        "transport.rest_error_info": "pass",
        "transport.rest_content_type": "pass",
        "transport.tasks_get_not_found": "pass",
    }


@pytest.mark.asyncio
async def test_missing_error_info_fails_and_plain_json_is_a_deviation():
    rows = await _rows(
        _rest_agent(error_info=False, content_type="application/json"),
        ("transport.rest_error_info", "transport.rest_content_type", "transport.jsonrpc_envelope"),
    )
    assert rows["transport.rest_error_info"].outcome == "fail"
    assert "ErrorInfo" in rows["transport.rest_error_info"].result.detail
    assert rows["transport.rest_content_type"].outcome == "warn"
    assert rows["transport.jsonrpc_envelope"].outcome == "skip"


@pytest.mark.asyncio
async def test_card_naming_an_unserved_rest_base_fails_as_missing_endpoint():
    def factory(base: str) -> Starlette:
        async def card(_r: Request) -> JSONResponse:
            return JSONResponse(_card(base, (HTTP_JSON, "/nowhere")))

        return Starlette(routes=[Route("/.well-known/agent-card.json", card)])

    rows = await _rows(factory, ("transport.send_message_result_shape",))
    row = rows["transport.send_message_result_shape"]
    assert row.outcome == "fail" and "no HTTP+JSON endpoint" in row.result.detail


@pytest.mark.asyncio
async def test_http_json_is_refused_for_a_0_3_agent():
    from tests.oracles.sdk_agents import build_sdk_agent

    async with serve(lambda base: build_sdk_agent(base, "0.3", rpc_path="/rpc")) as url:
        with pytest.raises(ValueError, match="HTTP\\+JSON sweeps cover A2A 1.0"):
            await run_sweep(url, push_receiver="off", binding="http-json")
