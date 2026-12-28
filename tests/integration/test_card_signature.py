"""AgentCard signature verification (A2A 1.0 §8.4) beyond the shared
verdict file: the generated field rules, the spec's own canonicalization
example, JCS numbers, cards signed by the a2a-sdk, keys fetched by jku,
and the --card-jwks flag."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from typer.testing import CliRunner

from a2a_testbed.cli.main import app
from a2a_testbed.contracts.transport.agent_card_signature_verifies import (
    check_card_signatures,
)
from a2a_testbed.contracts.transport.card_signature import (
    CARD_JWKS_ENV,
    SCHEMA_PATH,
    KeyStore,
    b64url_encode,
    canonical_payload,
    jcs,
)
from tests.oracles.sdk_agents import serve

ROOT = Path(__file__).resolve().parents[2]
VERDICTS = json.loads((ROOT / "tests/fixtures/card_verdicts.json").read_text(encoding="utf-8"))


def _case(case_id: str) -> dict:
    return copy.deepcopy(next(c["card"] for c in VERDICTS["cases"] if c["id"] == case_id))


def _key() -> tuple[ec.EllipticCurvePrivateKey, dict]:
    priv = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(priv.public_key()))
    jwk["kid"] = "k1"
    return priv, jwk


def _sign(card: dict, priv, header: dict) -> dict:
    protected = b64url_encode(json.dumps(header).encode())
    payload = jcs(canonical_payload(card, "spec")).encode()
    algo = jwt.get_algorithm_by_name("ES256")
    sig = algo.sign(f"{protected}.{b64url_encode(payload)}".encode(), priv)
    return dict(card, signatures=[{"protected": protected, "signature": b64url_encode(sig)}])


# -- field rules -------------------------------------------------------------


def test_committed_field_rules_match_the_installed_sdk():
    script = ROOT / "scripts/gen_card_canonical_schema.py"
    spec = importlib.util.spec_from_file_location("gen_card_canonical_schema", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert SCHEMA_PATH.read_text(encoding="utf-8") == module.render(), (
        "card_canonical_schema.json is stale: run scripts/gen_card_canonical_schema.py"
    )


def test_spec_canonicalization_example():
    # A2A 1.0 §8.4.1, "Example of Default Value Removal", verbatim.
    card = {
        "name": "Example Agent",
        "description": "",
        "capabilities": {"streaming": False, "pushNotifications": False, "extensions": []},
        "skills": [],
    }
    assert jcs(canonical_payload(card, "spec")) == (
        '{"capabilities":{"pushNotifications":false,"streaming":false},'
        '"description":"","name":"Example Agent","skills":[]}'
    )


@pytest.mark.parametrize(
    ("value", "text"),
    [(1, "1"), (1.0, "1"), (-0.5, "-0.5"), (1e-7, "1e-7"), (1e21, "1e+21"), (123.456, "123.456")],
)
def test_jcs_numbers_use_ecmascript_form(value, text):
    assert jcs(value) == text


def test_jcs_sorts_keys_by_utf16_code_units():
    # U+1F600 (a surrogate pair) sorts before U+FFFD in UTF-16.
    assert jcs({"\ufffd": 1, "\U0001f600": 2}) == '{"\U0001f600":2,"\ufffd":1}'


# -- cards signed by the a2a-sdk --------------------------------------------


def _sdk_signed(card: dict, priv) -> list:
    from a2a.types import AgentCard
    from a2a.utils.signing import create_agent_card_signer
    from google.protobuf.json_format import MessageToDict, ParseDict

    signer = create_agent_card_signer(
        priv, {"kid": "k1", "alg": "ES256", "typ": "JOSE", "jku": None}
    )
    return MessageToDict(signer(ParseDict(card, AgentCard())))["signatures"]


@pytest.mark.asyncio
async def test_a_card_signed_by_the_a2a_sdk_verifies():
    priv, jwk = _key()
    card = _case("valid_1_0")
    card["signatures"] = _sdk_signed(card, priv)
    keys = KeyStore(json.dumps({"keys": [jwk]}))
    assert await check_card_signatures(card, keys) is None


@pytest.mark.asyncio
async def test_sdk_signature_over_an_empty_required_field_is_a_deviation():
    priv, jwk = _key()
    card = _case("valid_1_0")
    card["description"] = ""
    card["signatures"] = _sdk_signed(card, priv)
    detail = await check_card_signatures(card, KeyStore(json.dumps({"keys": [jwk]})))
    assert detail and "a2a-sdk signer's form" in detail


# -- keys from jku -----------------------------------------------------------


def _key_server(jwks: dict, status: int = 200):
    def factory(_base: str) -> Starlette:
        async def keys(_request):
            if status != 200:
                return Response(status_code=status)
            return JSONResponse(jwks)

        return Starlette(routes=[Route("/jwks.json", keys)])

    return factory


@pytest.mark.asyncio
async def test_key_from_jku_over_http_verifies_with_a_deviation():
    priv, jwk = _key()
    async with serve(_key_server({"keys": [jwk]})) as base:
        jku = f"{base}/jwks.json"
        card = _sign(
            _case("valid_1_0"), priv, {"alg": "ES256", "typ": "JOSE", "kid": "k1", "jku": jku}
        )
        detail = await check_card_signatures(card, KeyStore(None))
    assert detail and "plain http" in detail


@pytest.mark.asyncio
async def test_unreadable_jku_skips():
    priv, _ = _key()
    async with serve(_key_server({}, status=404)) as base:
        jku = f"{base}/jwks.json"
        card = _sign(
            _case("valid_1_0"), priv, {"alg": "ES256", "typ": "JOSE", "kid": "k1", "jku": jku}
        )
        detail = await check_card_signatures(card, KeyStore(None))
    assert detail and detail.startswith("skipped") and "HTTP 404" in detail


# -- the CLI flag ------------------------------------------------------------


@pytest.mark.parametrize(
    ("case_id", "with_keys", "exit_code"),
    [("signed_es256", True, 0), ("signed_tampered", True, 1), ("signed_es256", False, 0)],
)
def test_lint_card_card_jwks_flag(case_id, with_keys, exit_code, tmp_path, monkeypatch):
    monkeypatch.setenv(CARD_JWKS_ENV, "")  # restored after the CLI sets it
    card = tmp_path / "card.json"
    card.write_text(json.dumps(_case(case_id)), encoding="utf-8")
    keys = tmp_path / "jwks.json"
    keys.write_text(json.dumps(VERDICTS["trustedJwks"]), encoding="utf-8")
    report = tmp_path / "out.json"
    args = ["lint-card", str(card), "-o", str(report), "--no-step-summary"]
    if with_keys:
        args += ["--card-jwks", str(keys)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == exit_code, result.output
    rows = json.loads(report.read_text(encoding="utf-8"))
    text = json.dumps(rows)
    assert "transport.agent_card_signature_verifies" in text
