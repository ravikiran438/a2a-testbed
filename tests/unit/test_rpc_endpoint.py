"""Choosing the JSON-RPC endpoint of a live sweep from the AgentCard."""

from __future__ import annotations

import pytest

from a2a_testbed.transport.dialect import Dialect
from a2a_testbed.transport.endpoint import (
    FROM_CARD,
    FROM_CARD_PATH,
    FROM_DEFAULT,
    FROM_OVERRIDE,
    card_rpc_url,
    resolve_rpc_endpoint,
)

DEFAULT = "/a2a/v1/"


def _card(*interfaces: dict) -> dict:
    return {"name": "x", "supportedInterfaces": list(interfaces)}


def _jsonrpc(url: str, version: str = "1.0") -> dict:
    return {"url": url, "protocolBinding": "JSONRPC", "protocolVersion": version}


def test_same_origin_card_url_is_used_as_is():
    card = _card(_jsonrpc("https://agent.example/a2a"))
    ep = resolve_rpc_endpoint("https://agent.example", card, Dialect.V1_0, DEFAULT)
    assert (ep.url, ep.source) == ("https://agent.example/a2a", FROM_CARD)
    assert "from the AgentCard" in ep.describe()


def test_root_url_in_the_card_is_respected():
    card = _card(_jsonrpc("https://agent.example"))
    ep = resolve_rpc_endpoint("https://agent.example/", card, Dialect.V1_0, DEFAULT)
    assert ep.url == "https://agent.example"


def test_another_origin_keeps_the_swept_host_and_takes_the_path():
    card = _card(_jsonrpc("https://prod.example/rpc?tenant=a"))
    ep = resolve_rpc_endpoint("http://127.0.0.1:8000", card, Dialect.V1_0, DEFAULT)
    assert (ep.url, ep.source) == ("http://127.0.0.1:8000/rpc?tenant=a", FROM_CARD_PATH)
    assert "https://prod.example/rpc?tenant=a" in ep.describe()
    assert "--rpc-url" in ep.describe()


def test_no_jsonrpc_interface_falls_back_to_the_default_path():
    card = _card({"url": "https://agent.example/grpc", "protocolBinding": "GRPC"})
    ep = resolve_rpc_endpoint("https://agent.example", card, Dialect.V1_0, DEFAULT)
    assert (ep.url, ep.source) == ("https://agent.example/a2a/v1/", FROM_DEFAULT)
    assert resolve_rpc_endpoint("https://a.example", {}, Dialect.V1_0, DEFAULT).source == (
        FROM_DEFAULT
    )


def test_the_interface_for_the_probed_version_wins():
    card = _card(_jsonrpc("https://a.example/v1rpc"), _jsonrpc("https://a.example/legacy", "0.3"))
    assert card_rpc_url(card, Dialect.V1_0) == "https://a.example/v1rpc"
    assert card_rpc_url(card, Dialect.V0_3) == "https://a.example/legacy"
    only_legacy = _card(_jsonrpc("https://a.example/legacy", "0.3"))
    assert card_rpc_url(only_legacy, Dialect.V1_0) == "https://a.example/legacy"


@pytest.mark.parametrize("bad", ["", "/a2a", "ftp://a.example/x", None, 3])
def test_interfaces_without_an_http_url_are_ignored(bad):
    assert card_rpc_url(_card(_jsonrpc(bad)), Dialect.V1_0) is None


def test_a_legacy_card_url_is_used():
    card = {
        "name": "legacy",
        "description": "d",
        "version": "1",
        "protocolVersion": "0.3.0",
        "url": "https://old.example/rpc",
        "preferredTransport": "JSONRPC",
        "capabilities": {},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [],
    }
    assert card_rpc_url(card, Dialect.V0_3) == "https://old.example/rpc"


def test_override_wins_and_must_be_absolute():
    card = _card(_jsonrpc("https://agent.example/a2a"))
    ep = resolve_rpc_endpoint(
        "https://agent.example", card, Dialect.V1_0, DEFAULT, override="https://x.example/r"
    )
    assert (ep.url, ep.source) == ("https://x.example/r", FROM_OVERRIDE)
    with pytest.raises(ValueError, match="absolute"):
        resolve_rpc_endpoint("https://a.example", card, Dialect.V1_0, DEFAULT, override="/r")
