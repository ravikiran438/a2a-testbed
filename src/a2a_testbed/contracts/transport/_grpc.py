# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""The gRPC binding (A2A 1.0 §10), behind the probe's call interface.

Like :mod:`._rest`, this module lets contracts ask for an operation and
read a JSON-RPC-shaped envelope back, here by calling the ``A2AService``
gRPC service with the a2a-sdk's generated stubs:

- Params are parsed into the method's request message; the response is
  turned back into its ProtoJSON form, the same JSON the other bindings
  carry.
- Service parameters (``A2A-Version``, ...) travel as lowercase metadata
  (§10.2).
- Errors are ``google.rpc.Status`` (§10.6), read from the
  ``grpc-status-details-bin`` trailer: the ``ErrorInfo`` reason gives the
  A2A error, turned into its JSON-RPC code with the §5.4 table.
  ``UNIMPLEMENTED`` reads as "method not found" (-32601).
- An unreachable server raises the same exceptions an unreachable HTTP
  agent does, so the runner scores it as an error, not a failure.

Needs ``grpcio`` (``pip install 'a2a-testbed[grpc]'``).
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from a2a_testbed.contracts.transport._rest import (
    A2A_DOMAIN,
    INTERNAL_ERROR,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    REASON_CODES,
)

#: op -> A2AService method name (a2a.proto).
METHODS: dict[str, str] = {
    "send": "SendMessage",
    "stream": "SendStreamingMessage",
    "get": "GetTask",
    "list": "ListTasks",
    "cancel": "CancelTask",
    "subscribe": "SubscribeToTask",
    "push_set": "CreateTaskPushNotificationConfig",
    "push_get": "GetTaskPushNotificationConfig",
    "push_list": "ListTaskPushNotificationConfigs",
    "push_delete": "DeleteTaskPushNotificationConfig",
    "extended_card": "GetExtendedAgentCard",
}
STREAMING = frozenset({"stream", "subscribe"})

ERROR_INFO_TYPE = "type.googleapis.com/google.rpc.ErrorInfo"
_STATUS_TRAILER = "grpc-status-details-bin"
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}

INSTALL_HINT = "gRPC sweeps need grpcio: pip install 'a2a-testbed[grpc]'"


def available() -> bool:
    try:
        import grpc  # noqa: F401
        from a2a.types import a2a_pb2_grpc  # noqa: F401
    except ImportError:
        return False
    return True


class ServiceMissing(AssertionError):
    """SendMessage is not served: there is no A2AService at the target."""


def parse_target(address: str) -> tuple[str, bool]:
    """(host:port, use TLS) for a gRPC interface address.

    a2a.proto defines ``AgentInterface.url`` as an absolute URL (its gRPC
    example is ``https://grpc.example.com/a2a``); ``http://``, ``grpc://``
    and ``grpcs://`` URLs and the common non-spec ``host:port`` form are
    accepted too (``transport.agent_card_url_well_formed`` reports the
    latter). A URL path cannot be honored by a standard gRPC client and is
    ignored. Without a scheme, TLS is used except for loopback hosts
    (§10.1: gRPC with TLS).
    """
    text = address.strip()
    if "://" in text:
        parts = urlsplit(text)
        secure = parts.scheme in ("https", "grpcs")
        host = parts.hostname or ""
        port = parts.port or (443 if secure else 80)
    else:
        parts = urlsplit("//" + text)
        host = parts.hostname or text
        port = parts.port or 443
        secure = host not in _LOOPBACK
    shown = f"[{host}]" if ":" in host else host
    return f"{shown}:{port}", secure


def _channel(target: str, secure: bool) -> Any:
    import grpc

    if secure:
        return grpc.aio.secure_channel(target, grpc.ssl_channel_credentials())
    return grpc.aio.insecure_channel(target)


def _stub_and_request(channel: Any, op: str, params: Any) -> tuple[Any, Any]:
    from a2a.types import a2a_pb2, a2a_pb2_grpc
    from google.protobuf.json_format import ParseDict

    method = METHODS[op]
    descriptor = a2a_pb2.DESCRIPTOR.services_by_name["A2AService"].methods_by_name[method]
    request_cls = getattr(a2a_pb2, descriptor.input_type.name)
    request = ParseDict(
        params if isinstance(params, dict) else {}, request_cls(), ignore_unknown_fields=True
    )
    stub = a2a_pb2_grpc.A2AServiceStub(channel)
    return getattr(stub, method), request


def _to_json(message: Any) -> Any:
    from google.protobuf.json_format import MessageToDict

    return MessageToDict(message)


def _metadata(headers: Optional[dict[str, str]]) -> list[tuple[str, str]]:
    return [
        (k.lower(), v)
        for k, v in (headers or {}).items()
        if k.lower() not in ("content-type", "accept")
    ]


def status_details(error: Any) -> tuple[Optional[str], Optional[str], list[Any]]:
    """(ErrorInfo reason, ErrorInfo domain, details as JSON) of an AioRpcError."""
    from google.protobuf.json_format import MessageToDict
    from google.rpc import error_details_pb2, status_pb2

    trailers = error.trailing_metadata() or ()
    raw = next((v for k, v in trailers if k == _STATUS_TRAILER), None)
    if raw is None:
        return None, None, []
    status = status_pb2.Status()
    try:
        status.ParseFromString(raw)
    except Exception:  # noqa: BLE001 - a malformed trailer is reported as no detail
        return None, None, []
    reason = domain = None
    details: list[Any] = []
    for any_detail in status.details:
        if any_detail.type_url == ERROR_INFO_TYPE:
            info = error_details_pb2.ErrorInfo()
            any_detail.Unpack(info)
            reason, domain = reason or info.reason, domain or info.domain
            details.append({"@type": ERROR_INFO_TYPE, **MessageToDict(info)})
        else:
            details.append({"@type": any_detail.type_url})
    return reason, domain, details


def _error_envelope(op: str, error: Any) -> dict[str, Any]:
    import grpc

    code = error.code()
    if code == grpc.StatusCode.UNAVAILABLE:
        raise httpx.ConnectError(f"gRPC target unavailable: {error.details()}")
    if code == grpc.StatusCode.DEADLINE_EXCEEDED:
        raise asyncio.TimeoutError(f"gRPC deadline exceeded on {METHODS[op]}")
    if code == grpc.StatusCode.UNIMPLEMENTED and op == "send":
        raise ServiceMissing(
            f"no A2AService at the gRPC target: SendMessage answered UNIMPLEMENTED "
            f"({error.details()})"
        )
    reason, _, details = status_details(error)
    if reason in REASON_CODES:
        mapped = REASON_CODES[reason]
    elif code == grpc.StatusCode.UNIMPLEMENTED:
        mapped = METHOD_NOT_FOUND
    elif code == grpc.StatusCode.NOT_FOUND:
        mapped = REASON_CODES["TASK_NOT_FOUND"]
    elif code == grpc.StatusCode.INVALID_ARGUMENT:
        mapped = INVALID_PARAMS
    else:
        mapped = INTERNAL_ERROR
    return {"error": {"code": mapped, "message": error.details() or "", "data": details}}


async def grpc_call(
    address: str,
    op: str,
    params: Any,
    *,
    headers: Optional[dict[str, str]] = None,
    timeout: float = 10.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Call ``op``: (envelope, {"code", "reason", "domain"})."""
    import grpc

    target, secure = parse_target(address)
    async with _channel(target, secure) as channel:
        try:
            method, request = _stub_and_request(channel, op, params)
        except Exception as exc:  # noqa: BLE001 - params the proto cannot hold
            envelope = {"error": {"code": INVALID_PARAMS, "message": f"bad params: {exc}"}}
            return envelope, {"code": "CLIENT_PARSE_ERROR", "reason": None, "domain": None}
        try:
            if op in STREAMING:
                # A streaming method called for one answer: its first
                # frame, as the HTTP bindings return their first SSE frame.
                call = method(request, metadata=_metadata(headers), timeout=timeout)
                response = None
                async for frame in call:
                    response = frame
                    call.cancel()
                    break
                if response is None:
                    meta = {"code": "OK", "reason": None, "domain": None}
                    return {"jsonrpc": "2.0", "id": None, "result": {}}, meta
            else:
                response = await method(request, metadata=_metadata(headers), timeout=timeout)
        except grpc.aio.AioRpcError as error:
            reason, domain, _ = status_details(error)
            meta = {"code": error.code().name, "reason": reason, "domain": domain}
            return _error_envelope(op, error), meta
    meta = {"code": "OK", "reason": None, "domain": None}
    return {"jsonrpc": "2.0", "id": None, "result": _to_json(response)}, meta


async def grpc_stream_frames(
    address: str,
    op: str,
    params: Any,
    *,
    timeout: float = 10.0,
    max_events: int = 50,
    headers: Optional[dict[str, str]] = None,
    stream_error: type[AssertionError],
) -> list[dict[str, Any]]:
    """Read a server stream; frames are ``StreamResponse`` objects as JSON.

    A failure before the first frame raises ``stream_error`` (the probe's
    SseFormatError) with the error as an envelope, as the HTTP bindings
    do; a failure after it ends the list with an error frame.
    """
    import json

    import grpc

    target, secure = parse_target(address)
    frames: list[dict[str, Any]] = []
    async with _channel(target, secure) as channel:
        method, request = _stub_and_request(channel, op, params)
        call = method(request, metadata=_metadata(headers), timeout=timeout)
        try:
            async for response in call:
                frames.append(_to_json(response))
                if len(frames) >= max_events:
                    call.cancel()
                    break
        except grpc.aio.AioRpcError as error:
            if error.code() == grpc.StatusCode.DEADLINE_EXCEEDED and frames:
                raise AssertionError(
                    f"{METHODS[op]} stream went silent for {timeout:g}s after "
                    f"{len(frames)} event(s) without closing (§3.1.2)"
                ) from error
            envelope = _error_envelope(op, error)
            if not frames:
                raise stream_error(
                    f"{METHODS[op]} failed with gRPC {error.code().name}",
                    body=json.dumps(envelope),
                ) from error
            frames.append({"jsonrpc": "2.0", "id": None, **envelope})
    return frames


def a2a_domain_ok(domain: Optional[str]) -> bool:
    return domain == A2A_DOMAIN
