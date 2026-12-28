# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""The HTTP+JSON binding (A2A 1.0 §11), behind the probe's call interface.

Contracts ask the probe for an operation ("send", "get", ...) and read a
JSON-RPC-shaped envelope back: ``{"result": ...}`` or ``{"error":
{"code": <A2A code>, ...}}``. For an agent swept over HTTP+JSON this
module makes the REST request instead and builds that same envelope, so
every contract that does not depend on the binding runs unchanged:

- Routes and bodies follow the ``google.api.http`` rules in a2a.proto:
  path variables come out of the params, GET/DELETE send the remaining
  scalar params as camelCase query parameters (§11.5), POST sends them
  as the body.
- Errors are ``google.rpc.Status`` JSON (§11.6). The A2A error comes
  from the ``google.rpc.ErrorInfo`` detail's ``reason`` and is turned
  into its JSON-RPC code with the §5.4 table. A route the agent does not
  serve (404/405/501 without a Status body) reads as "method not found"
  (-32601), as on JSON-RPC.
- Streams (§11.7) carry bare ``StreamResponse`` objects in ``data:``.

The HTTP status and content type of each response are returned next to
the envelope (the probe keeps them as ``last_http``) for the REST-only
contracts; the envelope itself holds only what the agent sent.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Optional
from urllib.parse import quote

import httpx

#: Request and response media type (§11.1, SHOULD).
A2A_JSON = "application/a2a+json"

#: op -> (HTTP method, path template, path params). From a2a.proto's
#: google.api.http annotations; {task_id} is the JSON field taskId.
ROUTES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "send": ("POST", "/message:send", ()),
    "stream": ("POST", "/message:stream", ()),
    "get": ("GET", "/tasks/{id}", ("id",)),
    "list": ("GET", "/tasks", ()),
    "cancel": ("POST", "/tasks/{id}:cancel", ("id",)),
    # §11.3.2 says POST; the proto annotation says GET. Sent as POST,
    # retried as GET on 405 (see _subscribe_methods).
    "subscribe": ("POST", "/tasks/{id}:subscribe", ("id",)),
    "push_set": ("POST", "/tasks/{taskId}/pushNotificationConfigs", ("taskId",)),
    "push_get": ("GET", "/tasks/{taskId}/pushNotificationConfigs/{id}", ("taskId", "id")),
    "push_list": ("GET", "/tasks/{taskId}/pushNotificationConfigs", ("taskId",)),
    "push_delete": ("DELETE", "/tasks/{taskId}/pushNotificationConfigs/{id}", ("taskId", "id")),
    "extended_card": ("GET", "/extendedAgentCard", ()),
}

#: google.rpc.ErrorInfo.reason (§11.6) -> JSON-RPC code (§5.4).
REASON_CODES: dict[str, int] = {
    "TASK_NOT_FOUND": -32001,
    "TASK_NOT_CANCELABLE": -32002,
    "PUSH_NOTIFICATION_NOT_SUPPORTED": -32003,
    "UNSUPPORTED_OPERATION": -32004,
    "CONTENT_TYPE_NOT_SUPPORTED": -32005,
    "INVALID_AGENT_RESPONSE": -32006,
    "EXTENDED_AGENT_CARD_NOT_CONFIGURED": -32007,
    "EXTENSION_SUPPORT_REQUIRED": -32008,
    "VERSION_NOT_SUPPORTED": -32009,
}

#: §5.4: the HTTP status each A2A error must use.
REASON_STATUS: dict[str, int] = {
    "TASK_NOT_FOUND": 404,
    "INVALID_AGENT_RESPONSE": 500,
    **{
        r: 400
        for r in (
            "TASK_NOT_CANCELABLE",
            "PUSH_NOTIFICATION_NOT_SUPPORTED",
            "UNSUPPORTED_OPERATION",
            "CONTENT_TYPE_NOT_SUPPORTED",
            "EXTENDED_AGENT_CARD_NOT_CONFIGURED",
            "EXTENSION_SUPPORT_REQUIRED",
            "VERSION_NOT_SUPPORTED",
        )
    },
}

ERROR_INFO_TYPE = "type.googleapis.com/google.rpc.ErrorInfo"
A2A_DOMAIN = "a2a-protocol.org"

METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class RouteMissing(AssertionError):
    """POST /message:send is not served: there is no HTTP+JSON endpoint."""


def build_request(
    base_url: str, op: str, params: Any
) -> tuple[str, str, Optional[dict[str, Any]], dict[str, str]]:
    """(method, url, json body or None, query params) for ``op``."""
    verb, template, path_params = ROUTES[op]
    remaining = dict(params) if isinstance(params, dict) else {}
    path = template
    for name in path_params:
        value = remaining.pop(name, None)
        path = path.replace("{" + name + "}", quote(str(value or ""), safe=""))
    url = base_url.rstrip("/") + path
    if verb in ("GET", "DELETE"):
        query = {k: _query_value(v) for k, v in remaining.items() if _is_scalar(v)}
        return verb, url, None, query
    return verb, url, remaining, {}


def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool)) or (
        isinstance(value, list) and all(isinstance(v, (str, int, float)) for v in value)
    )


def _query_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"  # §11.5: lowercase booleans
    if isinstance(value, list):
        return ",".join(str(v) for v in value)
    return str(value)


def error_info(body: Any) -> Optional[dict[str, Any]]:
    """The A2A ``google.rpc.ErrorInfo`` detail of a Status body, if any."""
    error = body.get("error") if isinstance(body, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    if not isinstance(details, list):
        return None
    for detail in details:
        if isinstance(detail, dict) and detail.get("@type") == ERROR_INFO_TYPE:
            return detail
    return None


def is_status_body(body: Any) -> bool:
    """A ``google.rpc.Status`` error object (``{"error": {"code": int}}``)."""
    error = body.get("error") if isinstance(body, dict) else None
    return isinstance(error, dict) and isinstance(error.get("code"), int)


def to_envelope(op: str, status: int, text: str) -> dict[str, Any]:
    """Turn one HTTP+JSON response into the probe's envelope shape."""
    try:
        body = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError:
        body = None
    if 200 <= status < 300:
        result = body if body is not None else {}
        return {"jsonrpc": "2.0", "id": None, "result": result}
    if not is_status_body(body):
        if op == "send" and status in (404, 405):
            raise RouteMissing(
                f"no HTTP+JSON endpoint: POST /message:send got HTTP {status} "
                "without a google.rpc.Status body"
            )
        code = METHOD_NOT_FOUND if status in (404, 405, 501) else _code_for_status(status)
        message = f"HTTP {status} without a google.rpc.Status body"
        return {"error": {"code": code, "message": message}}
    error = body["error"]
    info = error_info(body)
    reason = info.get("reason") if info else None
    if isinstance(reason, str) and reason in REASON_CODES:
        code = REASON_CODES[reason]
    elif op in ("get", "cancel", "subscribe") or op.startswith("push_"):
        # A Status 404 for a task route without ErrorInfo: task not found
        # in substance; rest_error_info reports the missing detail.
        code = REASON_CODES["TASK_NOT_FOUND"] if status == 404 else _code_for_status(status)
    else:
        code = _code_for_status(status)
    out = {"code": code, "message": str(error.get("message") or ""), "data": error.get("details")}
    return {"error": out}


def _code_for_status(status: int) -> int:
    if status in (404, 405, 501):
        return METHOD_NOT_FOUND
    if status in (400, 422):
        return INVALID_PARAMS
    if status == 415:
        return REASON_CODES["CONTENT_TYPE_NOT_SUPPORTED"]
    return INTERNAL_ERROR


def request_headers(
    extra: Optional[dict[str, str]] = None, *, stream: bool = False
) -> dict[str, str]:
    headers = {
        "content-type": A2A_JSON,
        "accept": "text/event-stream" if stream else f"{A2A_JSON}, application/json",
    }
    headers.update(extra or {})
    return headers


async def rest_call(
    base_url: str,
    op: str,
    params: Any,
    *,
    headers: Optional[dict[str, str]] = None,
    timeout: float = 10.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Make the REST request for ``op``: (envelope, {"status",
    "contentType", "body"})."""
    verb, url, body, query = build_request(base_url, op, params)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.request(
            verb,
            url,
            params=query or None,
            content=None if body is None else json.dumps(body),
            headers=request_headers(headers),
        )
    http = {
        "status": resp.status_code,
        "contentType": resp.headers.get("content-type", ""),
        "body": resp.text,
    }
    return to_envelope(op, resp.status_code, resp.text), http


def _subscribe_methods(op: str) -> tuple[str, ...]:
    return ("POST", "GET") if op == "subscribe" else (ROUTES[op][0],)


async def rest_stream_frames(
    base_url: str,
    op: str,
    params: Any,
    *,
    timeout: float = 10.0,
    max_events: int = 50,
    headers: Optional[dict[str, str]] = None,
    sse_error: type[AssertionError],
    parse_block: Any,
) -> list[dict[str, Any]]:
    """Consume an HTTP+JSON SSE stream; frames are bare StreamResponses.

    A non-SSE answer raises ``sse_error`` (the probe's SseFormatError)
    with the error rewritten as an envelope, so ``error_code`` gives the
    A2A code exactly as for JSON-RPC.
    """
    _, url, body, query = build_request(base_url, op, params)
    events: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=timeout) as client:
        for verb in _subscribe_methods(op):
            async with client.stream(
                verb,
                url,
                params=query or None,
                content=None if verb == "GET" or body is None else json.dumps(body),
                headers=request_headers(headers, stream=True),
            ) as resp:
                ctype = resp.headers.get("content-type", "")
                if "text/event-stream" not in ctype:
                    text = (await resp.aread()).decode("utf-8", "replace")
                    if resp.status_code == 405 and verb == "POST" and op == "subscribe":
                        continue  # the proto's GET form
                    envelope = to_envelope(op, resp.status_code, text)
                    raise sse_error(
                        f"expected text/event-stream, got {ctype!r} (HTTP {resp.status_code})",
                        body=json.dumps(envelope),
                    )
                buffer = ""
                try:
                    async for chunk in resp.aiter_text():
                        buffer += chunk
                        held = "\r" if buffer.endswith("\r") else ""
                        if held:
                            buffer = buffer[:-1]
                        buffer = buffer.replace("\r\n", "\n").replace("\r", "\n")
                        while "\n\n" in buffer:
                            raw, buffer = buffer.split("\n\n", 1)
                            parsed = parse_block(raw)
                            if parsed is not None:
                                events.append(parsed)
                                if len(events) >= max_events:
                                    return events
                        buffer += held
                except httpx.ReadTimeout as exc:
                    raise AssertionError(
                        f"{verb} {url} stream went silent for {timeout:g}s after "
                        f"{len(events)} event(s) without closing (§3.1.2)"
                    ) from exc
                buffer = buffer.replace("\r\n", "\n").replace("\r", "\n")
                if buffer.strip():
                    parsed = parse_block(buffer)
                    if parsed is not None:
                        events.append(parsed)
                return events
    return events


def fresh_id() -> str:
    return "rest-" + uuid.uuid4().hex[:8]
