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


@dataclass(frozen=True)
class RpcEndpoint:
    """The JSON-RPC URL a sweep uses, and how it was chosen."""

    url: str
    source: str
    advertised: Optional[str] = None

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
        return f"{self.url} (default path; the AgentCard lists no JSON-RPC interface)"


def _is_http_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _same_version(advertised: Any, dialect: d.Dialect) -> bool:
    return str(advertised or "").split(".")[:2] == dialect.value.split(".")[:2]


def card_rpc_url(card: Any, dialect: d.Dialect) -> Optional[str]:
    """The JSON-RPC URL a card advertises for ``dialect``, if any.

    Prefers a ``JSONRPC`` interface declaring that protocol version, then
    the first ``JSONRPC`` interface; interfaces without an absolute
    http(s) URL are ignored.
    """
    if not isinstance(card, dict) or not card:
        return None
    card_v1 = d.card_to_v10_json(card)
    interfaces = card_v1.get("supportedInterfaces") if isinstance(card_v1, dict) else None
    if not isinstance(interfaces, list):
        return None
    jsonrpc = [
        i
        for i in interfaces
        if isinstance(i, dict)
        and str(i.get("protocolBinding") or "").upper() == "JSONRPC"
        and _is_http_url(i.get("url"))
    ]
    for interface in jsonrpc:
        if _same_version(interface.get("protocolVersion"), dialect):
            return interface["url"]
    return jsonrpc[0]["url"] if jsonrpc else None


def resolve_rpc_endpoint(
    agent_url: str,
    card: Any,
    dialect: d.Dialect,
    default_path: str,
    *,
    override: Optional[str] = None,
) -> RpcEndpoint:
    """Pick the JSON-RPC URL for a sweep of ``agent_url``."""
    if override:
        if not _is_http_url(override):
            raise ValueError(f"--rpc-url must be an absolute http(s) URL; got {override!r}")
        return RpcEndpoint(override, FROM_OVERRIDE)
    advertised = card_rpc_url(card, dialect)
    if advertised is None:
        return RpcEndpoint(agent_url.rstrip("/") + default_path, FROM_DEFAULT)
    swept, card_parts = urlsplit(agent_url), urlsplit(advertised)
    if (swept.scheme, swept.netloc.lower()) == (card_parts.scheme, card_parts.netloc.lower()):
        return RpcEndpoint(advertised, FROM_CARD, advertised)
    rebased = urlunsplit((swept.scheme, swept.netloc, card_parts.path or "/", card_parts.query, ""))
    return RpcEndpoint(rebased, FROM_CARD_PATH, advertised)
