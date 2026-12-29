"""The gRPC binding (A2A 1.0 §10): addresses, picking the binding, and the
gRPC-only contract against hand-built servers that break it. The a2a-sdk's
own gRPC server is covered by the oracle matrix."""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import AsyncIterator

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from a2a_testbed.conformance import run_sweep
from a2a_testbed.contracts.transport import _grpc
from a2a_testbed.transport import dialect as d
from a2a_testbed.transport.endpoint import (
    GRPC,
    HTTP_JSON,
    JSONRPC,
    choose_binding,
    resolve_rpc_endpoint,
)
from tests.oracles.sdk_agents import free_port, serve

grpc = pytest.importorskip("grpc", reason="gRPC tests need the grpc extra")


# -- addresses and binding choice --------------------------------------------


@pytest.mark.parametrize(
    ("address", "target", "secure"),
    [
        ("https://grpc.example.test/a2a", "grpc.example.test:443", True),
        ("http://127.0.0.1:50051", "127.0.0.1:50051", False),
        ("grpcs://grpc.example.test:8443", "grpc.example.test:8443", True),
        ("grpc.example.test:8443", "grpc.example.test:8443", True),
        ("localhost:50051", "localhost:50051", False),
        ("[::1]:50051", "[::1]:50051", False),
    ],
)
def test_addresses_become_channel_targets(address, target, secure):
    assert _grpc.parse_target(address) == (target, secure)


def _card(*interfaces: tuple[str, str]) -> dict:
    return {
        "name": "gRPC fixture",
        "description": "gRPC binding test agent",
        "version": "1.0.0",
        "supportedInterfaces": [
            {"url": url, "protocolBinding": binding, "protocolVersion": "1.0"}
            for binding, url in interfaces
        ],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [{"id": "echo", "name": "Echo", "description": "Echo.", "tags": ["echo"]}],
    }


def test_auto_uses_grpc_only_when_nothing_else_is_offered():
    grpc_only = _card((GRPC, "https://a.example.test/a2a"))
    rest_and_grpc = _card(
        (GRPC, "https://a.example.test:8443"), (HTTP_JSON, "https://a.example.test/rest")
    )
    assert choose_binding(grpc_only, d.Dialect.V1_0) == GRPC
    assert choose_binding(rest_and_grpc, d.Dialect.V1_0) == HTTP_JSON
    assert choose_binding(grpc_only, d.Dialect.V0_3) == JSONRPC


def test_a_card_on_another_host_is_swept_on_the_swept_host_at_its_port():
    card = _card((GRPC, "https://prod.example.test:8443"))
    endpoint = resolve_rpc_endpoint(
        "https://preview.example.test", card, d.Dialect.V1_0, "/a2a/v1/", binding=GRPC
    )
    assert endpoint.url == "https://preview.example.test:8443"
    assert endpoint.advertised == "https://prod.example.test:8443"


# -- hand-built gRPC servers --------------------------------------------------


def _agent(*, error_info: bool, serve_send: bool = True):
    from a2a.types import Message, Part, Role, SendMessageResponse, a2a_pb2_grpc
    from google.protobuf import any_pb2
    from google.rpc import code_pb2, error_details_pb2, status_pb2

    class Servicer(a2a_pb2_grpc.A2AServiceServicer):
        async def SendMessage(self, request, context):  # noqa: N802 - gRPC method name
            if not serve_send:
                await context.abort(grpc.StatusCode.UNIMPLEMENTED, "not here")
            reply = Message(
                message_id=uuid.uuid4().hex, role=Role.ROLE_AGENT, parts=[Part(text="ok")]
            )
            return SendMessageResponse(message=reply)

        async def GetTask(self, request, context):  # noqa: N802
            status = status_pb2.Status(code=code_pb2.NOT_FOUND, message="no such task")
            if error_info:
                detail = any_pb2.Any()
                detail.Pack(
                    error_details_pb2.ErrorInfo(reason="TASK_NOT_FOUND", domain="a2a-protocol.org")
                )
                status.details.append(detail)
            await context.abort(
                grpc.StatusCode.NOT_FOUND,
                "no such task",
                trailing_metadata=(("grpc-status-details-bin", status.SerializeToString()),),
            )

    port = free_port()

    def factory(_base: str) -> Starlette:
        async def card(_r):
            return JSONResponse(_card((GRPC, f"http://127.0.0.1:{port}")))

        @contextlib.asynccontextmanager
        async def lifespan(_app) -> AsyncIterator[None]:
            server = grpc.aio.server()
            a2a_pb2_grpc.add_A2AServiceServicer_to_server(Servicer(), server)
            server.add_insecure_port(f"127.0.0.1:{port}")
            await server.start()
            try:
                yield
            finally:
                await server.stop(grace=None)

        return Starlette(routes=[Route("/.well-known/agent-card.json", card)], lifespan=lifespan)

    return factory


async def _rows(factory, only):
    async with serve(factory) as url:
        report = await run_sweep(url, push_receiver="off", only=only)
    assert report.binding == GRPC
    return {row.id: row for row in report.rows}


@pytest.mark.asyncio
async def test_error_info_present_passes():
    rows = await _rows(
        _agent(error_info=True), ("transport.grpc_error_info", "transport.tasks_get_not_found")
    )
    assert {i: r.outcome for i, r in rows.items()} == {
        "transport.grpc_error_info": "pass",
        "transport.tasks_get_not_found": "pass",
    }


@pytest.mark.asyncio
async def test_missing_error_info_fails_and_http_rules_skip():
    rows = await _rows(
        _agent(error_info=False),
        (
            "transport.grpc_error_info",
            "transport.jsonrpc_envelope",
            "transport.rest_error_info",
            "transport.streaming_response_content_type",
        ),
    )
    assert rows["transport.grpc_error_info"].outcome == "fail"
    assert "ErrorInfo" in rows["transport.grpc_error_info"].result.detail
    for cid in (
        "transport.jsonrpc_envelope",
        "transport.rest_error_info",
        "transport.streaming_response_content_type",
    ):
        assert rows[cid].outcome == "skip", (cid, rows[cid].result.detail)


@pytest.mark.asyncio
async def test_unimplemented_send_is_a_missing_endpoint():
    rows = await _rows(
        _agent(error_info=True, serve_send=False), ("transport.send_message_result_shape",)
    )
    row = rows["transport.send_message_result_shape"]
    assert row.outcome == "fail" and "no A2AService" in row.result.detail
