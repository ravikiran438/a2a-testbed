# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Reference A2A agents built on the official a2a-sdk, for conformance tests.

The conformance contracts are only as good as the oracle they are
validated against. These agents are built from the a2a-sdk's own server
stack (``DefaultRequestHandler`` + ``create_jsonrpc_routes``), so their
wire behaviour is by construction what the spec's reference SDK does:

- ``"1.0"``: a pure A2A 1.0 agent (1.0 card, 1.0 methods only).
- ``"0.3"``: a legacy agent — a 0.3-layout card, served through the
  SDK's ``enable_v0_3_compat`` adapter so 0.3 clients (no
  ``A2A-Version`` header, ``message/send`` …) get 0.3 payloads.
- ``"dual"``: one endpoint serving both, advertised the way the SDK
  does it (1.0 card + 0.3 interface, 0.3 fields merged into the card).

Both run an "echo over time" executor that mirrors the hosted
reference task runner: the text may carry ``count: N`` and the agent
emits N artifacts 50ms apart before completing, so contracts can act on
a task while it is still running.

A tiny push-notification receiver (:func:`build_push_receiver`) mirrors
``push.a2a-testbed.com`` so ``push_fires_on_completion`` can run offline.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import socket
from collections.abc import AsyncIterator

import httpx
import jwt
import uvicorn
from a2a.helpers.proto_helpers import new_task_from_user_message, new_text_message
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes.agent_card_routes import create_agent_card_routes
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes
from a2a.server.routes.rest_routes import create_rest_routes
from a2a.server.tasks import (
    BasePushNotificationSender,
    InMemoryPushNotificationConfigStore,
    InMemoryTaskStore,
    TaskUpdater,
)
from a2a.utils.signing import create_agent_card_signer
from cryptography.hazmat.primitives.asymmetric import ec
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    Part,
)
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from a2a_testbed.contracts.push_receiver import (  # re-exported for tests
    build_push_receiver as build_push_receiver,
)
from a2a_testbed.transport.dialect import card_to_v03_json

CARD_PATH = "/.well-known/agent-card.json"
RPC_PATH = "/a2a/v1/"


class EchoOverTimeExecutor(AgentExecutor):
    """Creates a Task and emits ``count: N`` artifacts 50ms apart."""

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        text = context.get_user_input()
        m = re.search(r"(?:count\s*:\s*)?(\d+)", text)
        count = max(1, min(int(m.group(1)), 20)) if m else 3
        task = context.current_task
        if task is None:
            task = new_task_from_user_message(context.message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.start_work()
        for i in range(1, count + 1):
            await asyncio.sleep(0.05)
            await updater.add_artifact([Part(text=f"unit {i}/{count}: {text}")], name=f"echo-{i}")
        await updater.complete()

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()


class MessageReplyExecutor(AgentExecutor):
    """Answers every message with a single Message and never creates a
    Task, the shape of a stateless agent (a checksum or echo service)."""

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        await event_queue.enqueue_event(
            new_text_message(f"echo: {context.get_user_input()}", context_id=context.context_id)
        )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise NotImplementedError("a message-only agent has no tasks to cancel")


#: Oracle kinds: ``task`` runs work as a Task with streaming and push
#: notifications; ``message`` replies with a Message and advertises
#: neither capability.
KINDS = ("task", "message")


def _card(
    base_url: str,
    protocol_versions: tuple[str, ...],
    rpc_path: str = RPC_PATH,
    kind: str = "task",
    binding: str = "JSONRPC",
    interface_url: str | None = None,
) -> AgentCard:
    with_task = kind == "task"
    return AgentCard(
        name=f"SDK oracle ({'/'.join(protocol_versions)}, {kind})",
        description="a2a-sdk reference agent used to validate the conformance contracts",
        version="1.0.0",
        supported_interfaces=[
            AgentInterface(
                url=interface_url or base_url.rstrip("/") + rpc_path,
                protocol_binding=binding,
                protocol_version=version,
            )
            for version in protocol_versions
        ],
        capabilities=AgentCapabilities(streaming=with_task, push_notifications=with_task),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[
            AgentSkill(
                id="echo_over_time" if with_task else "echo",
                name="Echo over time" if with_task else "Echo",
                description=(
                    "Echo the input over N artifact updates."
                    if with_task
                    else "Echo the input in one message."
                ),
                tags=["echo"],
            )
        ],
    )


# Every 1.0 and dual oracle signs its card with the a2a-sdk's own signer,
# so the matrix checks that transport.agent_card_signature_verifies
# accepts what the reference SDK produces. A throwaway key per test run;
# tests trust it through ORACLE_JWKS (the --card-jwks value).
_SIGNING_KEY = ec.generate_private_key(ec.SECP256R1())
ORACLE_KID = "oracle-1"
ORACLE_JWKS = json.dumps(
    {
        "keys": [
            dict(
                json.loads(jwt.algorithms.ECAlgorithm.to_jwk(_SIGNING_KEY.public_key())),
                kid=ORACLE_KID,
            )
        ]
    }
)


def _signed(card: AgentCard) -> AgentCard:
    signer = create_agent_card_signer(
        _SIGNING_KEY, {"kid": ORACLE_KID, "alg": "ES256", "typ": "JOSE", "jku": None}
    )
    return signer(card)


def build_sdk_agent(
    base_url: str,
    protocol_version: str,
    *,
    rpc_path: str = RPC_PATH,
    kind: str = "task",
    binding: str = "JSONRPC",
    grpc_address: str = "url",
) -> Starlette:
    """A Starlette app serving an a2a-sdk agent in the given protocol version.

    ``protocol_version`` is ``"1.0"``, ``"0.3"`` or ``"dual"``: the SDK's
    own dual-version setup, a 1.0 card that also lists a 0.3 interface
    (the SDK merges the 0.3 top-level fields into the served card) with
    ``enable_v0_3_compat`` on the same endpoint. JSON-RPC is served at
    ``rpc_path`` only; every other path answers 404, so a client that
    ignores the card's endpoint fails instead of passing by accident.
    ``kind`` is one of :data:`KINDS`.

    ``binding="HTTP+JSON"`` serves the SDK's REST routes (§11) under
    ``rpc_path`` instead, for A2A 1.0 only, and advertises that interface.

    ``binding="GRPC"`` runs the SDK's ``GrpcHandler`` on a grpc.aio server
    on its own loopback port for the app's lifetime (A2A 1.0 only) and
    advertises it as ``http://127.0.0.1:<port>`` (``grpc_address="url"``,
    the absolute-URL form a2a.proto requires) or ``127.0.0.1:<port>``
    (``"hostport"``, a common non-spec form); the app serves the card.
    """
    if kind not in KINDS:
        raise ValueError(f"unknown oracle kind {kind!r}")
    versions = ("1.0", "0.3") if protocol_version == "dual" else (protocol_version,)
    if binding not in ("JSONRPC", "HTTP+JSON", "GRPC"):
        raise ValueError(f"unknown oracle binding {binding!r}")
    if binding != "JSONRPC" and protocol_version != "1.0":
        raise ValueError(f"the {binding} oracle serves A2A 1.0 only")
    grpc_port = free_port() if binding == "GRPC" else None
    interface_url = None
    if grpc_port is not None:
        hostport = f"127.0.0.1:{grpc_port}"
        interface_url = hostport if grpc_address == "hostport" else f"http://{hostport}"
    card = _card(base_url, versions, rpc_path, kind, binding, interface_url)
    push_store = InMemoryPushNotificationConfigStore()
    handler = DefaultRequestHandler(
        agent_executor=EchoOverTimeExecutor() if kind == "task" else MessageReplyExecutor(),
        task_store=InMemoryTaskStore(),
        agent_card=card,
        push_config_store=push_store,
        push_sender=BasePushNotificationSender(httpx.AsyncClient(timeout=5.0), push_store),
    )
    legacy_only = protocol_version.startswith("0.")
    if binding == "GRPC":
        routes = []
    elif binding == "HTTP+JSON":
        routes = create_rest_routes(handler, path_prefix=rpc_path.rstrip("/"))
    else:
        routes = create_jsonrpc_routes(
            handler, rpc_path, enable_v0_3_compat=protocol_version != "1.0"
        )
    if legacy_only:
        card_json = card_to_v03_json(card)

        async def legacy_card(_request: Request) -> JSONResponse:
            return JSONResponse(card_json)

        routes.append(Route(CARD_PATH, legacy_card, methods=["GET"]))
    else:
        # First: the SDK's REST routes end in a catch-all /{tenant} mount
        # that would otherwise swallow the well-known card path.
        routes[:0] = create_agent_card_routes(_signed(card), card_url=CARD_PATH)
    if grpc_port is None:
        return Starlette(routes=routes)

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        import grpc
        from a2a.server.request_handlers.grpc_handler import GrpcHandler
        from a2a.types import a2a_pb2_grpc

        server = grpc.aio.server()
        a2a_pb2_grpc.add_A2AServiceServicer_to_server(GrpcHandler(handler), server)
        server.add_insecure_port(f"127.0.0.1:{grpc_port}")
        await server.start()
        try:
            yield
        finally:
            await server.stop(grace=None)

    return Starlette(routes=routes, lifespan=lifespan)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.asynccontextmanager
async def serve(app_factory, port: int | None = None) -> AsyncIterator[str]:
    """Run ``app_factory(base_url)`` under uvicorn; yield the base URL."""
    port = port or free_port()
    base_url = f"http://127.0.0.1:{port}"
    app = app_factory(base_url)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.025)
    try:
        yield base_url
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await task
