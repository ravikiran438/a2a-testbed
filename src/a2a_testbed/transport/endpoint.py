# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Where a live sweep sends its JSON-RPC calls.

An A2A 1.0 agent names its endpoint in the AgentCard:
``supportedInterfaces[].url`` for the ``JSONRPC`` binding (§8.3.1; a 0.3
card's top-level ``url`` is converted to the same shape). A sweep uses
that URL, so an agent serving JSON-RPC at ``/a2a``, ``/rpc`` or the root
is probed where it actually listens.

A card often advertises a URL on another origin than the one being swept
(a preview deployment whose card still names production, or a local run
of a card written for its public host). Sweeping a different host than
the one asked for would be surprising, so in that case the card's *path*
is used on the swept origin and the advertised URL is reported; an
explicit ``--rpc-url`` overrides everything. A card without a JSON-RPC
interface falls back to the transport's default path.

The same applies to the HTTP+JSON binding (§11): its interface URL is
the base the REST routes hang off. ``choose_binding`` picks which one a
sweep speaks: JSON-RPC when the card offers it, else HTTP+JSON when the
card offers that, unless ``--binding`` asks for one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit

from a2a_testbed.transport import dialect as d

#: How the endpoint was chosen.
FROM_OVERRIDE = "override"
FROM_CARD = "card"
FROM_CARD_PATH = "card-path"
FROM_DEFAULT = "default"


#: AgentInterface.protocolBinding values a sweep can speak (§4.4.6).
JSONRPC = "JSONRPC"
HTTP_JSON = "HTTP+JSON"
GRPC = "GRPC"
#: --binding choices -> binding (None: pick from the card).
BINDING_CHOICES = {"auto": None, "jsonrpc": JSONRPC, "http-json": HTTP_JSON, "grpc": GRPC}


@dataclass(frozen=True)
class RpcEndpoint:
    """The URL a sweep sends its calls to, and how it was chosen.

    For JSON-RPC it is the endpoint every call is POSTed to; for
    HTTP+JSON it is the base URL of the REST routes."""

    url: str
    source: str
    advertised: Optional[str] = None
    binding: str = JSONRPC

    def describe(self) -> str:
        if self.source == FROM_OVERRIDE:
            return f"{self.url} (--rpc-url)"
        if self.source == FROM_CARD:
            return f"{self.url} (from the AgentCard)"
        if self.source == FROM_CARD_PATH:
            return (
                f"{self.url} (the AgentCard's path on the swept host; the card "
                f"advertises {self.advertised}, pass --rpc-url to sweep that instead)"
            )
        name = "JSON-RPC" if self.binding == JSONRPC else self.binding
        return f"{self.url} (default path; the AgentCard lists no {name} interface)"


def _is_http_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _is_grpc_address(value: Any) -> bool:
    """A gRPC interface address: host:port, or an http(s)/grpc(s) URL."""
    if not isinstance(value, str) or not value.strip():
        return False
    if "://" in value:
        parts = urlsplit(value)
        return parts.scheme in ("http", "https", "grpc", "grpcs") and bool(parts.netloc)
    try:
        return urlsplit("//" + value).port is not None
    except ValueError:
        return False


def _usable_url(value: Any, binding: str) -> bool:
    return _is_grpc_address(value) if binding == GRPC else _is_http_url(value)


def _same_version(advertised: Any, dialect: d.Dialect) -> bool:
    return str(advertised or "").split(".")[:2] == dialect.value.split(".")[:2]


def card_interface_url(card: Any, dialect: d.Dialect, binding: str = JSONRPC) -> Optional[str]:
    """The URL a card advertises for ``binding`` in ``dialect``, if any.

    Prefers an interface of that binding declaring that protocol
    version, then the first one of that binding; interfaces without an
    absolute http(s) URL are ignored.
    """
    if not isinstance(card, dict) or not card:
        return None
    card_v1 = d.card_to_v10_json(card)
    interfaces = card_v1.get("supportedInterfaces") if isinstance(card_v1, dict) else None
    if not isinstance(interfaces, list):
        return None
    matching = [
        i
        for i in interfaces
        if isinstance(i, dict)
        and str(i.get("protocolBinding") or "").upper() == binding
        and _usable_url(i.get("url"), binding)
    ]
    for interface in matching:
        if _same_version(interface.get("protocolVersion"), dialect):
            return interface["url"]
    return matching[0]["url"] if matching else None


def card_rpc_url(card: Any, dialect: d.Dialect) -> Optional[str]:
    """The JSON-RPC URL a card advertises for ``dialect``, if any."""
    return card_interface_url(card, dialect, JSONRPC)


def choose_binding(card: Any, dialect: d.Dialect, requested: Optional[str] = None) -> str:
    """The binding a sweep speaks: ``requested`` when given, else
    JSON-RPC if the card offers it, else HTTP+JSON, else gRPC (both A2A
    1.0 only), else JSON-RPC."""
    if requested:
        return requested
    if card_interface_url(card, dialect, JSONRPC):
        return JSONRPC
    if dialect is d.Dialect.V1_0:
        for binding in (HTTP_JSON, GRPC):
            if card_interface_url(card, dialect, binding):
                return binding
    return JSONRPC


def resolve_rpc_endpoint(
    agent_url: str,
    card: Any,
    dialect: d.Dialect,
    default_path: str,
    *,
    override: Optional[str] = None,
    binding: str = JSONRPC,
) -> RpcEndpoint:
    """Pick the endpoint (JSON-RPC) or base URL (HTTP+JSON) for a sweep
    of ``agent_url``. HTTP+JSON's default is the agent URL itself."""
    if override:
        if not _usable_url(override, binding):
            kind = (
                "a gRPC address (host:port or URL)"
                if binding == GRPC
                else "an absolute http(s) URL"
            )
            raise ValueError(f"--rpc-url must be {kind}; got {override!r}")
        return RpcEndpoint(override, FROM_OVERRIDE, binding=binding)
    advertised = card_interface_url(card, dialect, binding)
    if advertised is None:
        if binding == GRPC:
            raise ValueError("the AgentCard lists no GRPC interface; pass --rpc-url host:port")
        path = default_path if binding == JSONRPC else ""
        return RpcEndpoint(agent_url.rstrip("/") + path, FROM_DEFAULT, binding=binding)
    if binding == GRPC:
        return _grpc_endpoint(agent_url, advertised)
    swept, card_parts = urlsplit(agent_url), urlsplit(advertised)
    if (swept.scheme, swept.netloc.lower()) == (card_parts.scheme, card_parts.netloc.lower()):
        return RpcEndpoint(advertised, FROM_CARD, advertised, binding=binding)
    rebased = urlunsplit((swept.scheme, swept.netloc, card_parts.path or "/", card_parts.query, ""))
    return RpcEndpoint(rebased, FROM_CARD_PATH, advertised, binding=binding)


def _grpc_endpoint(agent_url: str, advertised: str) -> RpcEndpoint:
    """gRPC listens on its own port, so only the host is compared: a card
    naming another host is swept on the swept host at the card's port."""
    swept_host = (urlsplit(agent_url).hostname or "").lower()
    if "://" in advertised:
        card_host = (urlsplit(advertised).hostname or "").lower()
    else:
        card_host = (urlsplit("//" + advertised).hostname or "").lower()
    if card_host == swept_host:
        return RpcEndpoint(advertised, FROM_CARD, advertised, binding=GRPC)
    port = urlsplit(advertised if "://" in advertised else "//" + advertised).port
    scheme = urlsplit(advertised).scheme if "://" in advertised else ""
    host = f"[{swept_host}]" if ":" in swept_host else swept_host
    rebased = f"{scheme}://{host}:{port}" if scheme else f"{host}:{port}"
    return RpcEndpoint(rebased, FROM_CARD_PATH, advertised, binding=GRPC)
