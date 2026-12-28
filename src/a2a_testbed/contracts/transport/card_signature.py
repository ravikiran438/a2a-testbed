# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""AgentCard signature verification helpers (A2A 1.0 §8.4).

Kept apart from the contract so the canonical forms can be tested on
their own and mirrored line for line by the browser validator
(playground/src/conformance/cardSignature.ts).

Four canonical forms are tried, in order:

- ``spec``: §8.4.1 exactly. Proto field presence decides what stays;
  REQUIRED fields are kept even when empty; fields the proto does not
  define are kept as received. The field rules come from
  card_canonical_schema.json, generated from the a2a-sdk descriptors.
- ``proto``: as ``spec``, without the fields the A2A 1.0 proto does not
  define. A card that only verifies this way carries fields outside the
  signature: the a2a-sdk's dual-version server adds the 0.3 top-level
  ``url``, ``preferredTransport`` and ``protocolVersion`` after signing.
- ``sdk``: what the a2a-sdk's own signer produces: unknown fields dropped
  by its proto parser, then REQUIRED fields that are empty
  (``description: ""``, ``skills: []``) and every empty string, list and
  object dropped too.
- ``raw``: the card as received, minus ``signatures``.

A signature that verifies over the ``spec`` form passes. One that only
verifies over another form is reported as a deviation that names it,
because a verifier following the spec would reject that card.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import httpx

SCHEMA_PATH = Path(__file__).with_name("card_canonical_schema.json")

# Trusted keys for card signatures: a JWKS file path, an http(s) URL, or
# the JWKS JSON itself. Set by --card-jwks.
CARD_JWKS_ENV = "A2A_TESTBED_CARD_JWKS"

# Asymmetric JWS algorithms (RFC 7518 §3.1, RFC 8037). A public card
# can't be verified with a shared secret, so HS* and "none" are refused.
SUPPORTED_ALGS = (
    "ES256",
    "ES384",
    "ES512",
    "RS256",
    "RS384",
    "RS512",
    "PS256",
    "PS384",
    "PS512",
    "EdDSA",
)

FORMS = ("spec", "proto", "sdk", "raw")


@lru_cache(maxsize=1)
def _schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# Canonical forms
# --------------------------------------------------------------------------


def _is_default(value: Any, spec: dict[str, Any]) -> bool:
    if spec["repeated"] or spec["map"]:
        return value in ([], {})
    kind = spec["kind"]
    if kind == "string":
        return value == ""
    if kind == "bool":
        return value is False
    if kind in ("integer", "number"):
        return value in (0, "0")
    if kind == "enum":
        return value in (spec.get("enumDefault"), 0)
    return False  # messages and opaque values carry presence


def _walk_value(
    value: Any, spec: dict[str, Any], keep_required: bool, unknown: list[str] | None, path: str
) -> Any:
    def one(item: Any, where: str) -> Any:
        if spec["kind"] == "message" and isinstance(item, dict):
            return _walk_message(item, spec["message"], keep_required, unknown, where)
        return item

    if spec["map"] and isinstance(value, dict):
        return {k: one(v, f"{path}.{k}") for k, v in value.items() if v is not None}
    if spec["repeated"] and isinstance(value, list):
        return [one(v, f"{path}[{i}]") for i, v in enumerate(value)]
    return one(value, path)


def _walk_message(
    obj: dict[str, Any],
    name: str,
    keep_required: bool,
    unknown: list[str] | None = None,
    path: str = "",
) -> dict[str, Any]:
    """Apply the §8.4.1 rules to one message. With ``unknown`` given,
    fields the proto does not define are dropped and their paths
    appended to it; otherwise they are kept as received."""
    fields = _schema()["messages"].get(name, {}).get("fields", {})
    out: dict[str, Any] = {}
    for key, value in obj.items():
        if value is None:
            continue
        where = f"{path}.{key}" if path else key
        spec = fields.get(key)
        if spec is None:
            if unknown is None:
                out[key] = value  # not in the proto: keep exactly as received
            else:
                unknown.append(where)
            continue
        processed = _walk_value(value, spec, keep_required, unknown, where)
        if keep_required and spec["required"]:
            out[key] = processed
        elif spec["presence"] and not (spec["repeated"] or spec["map"]):
            out[key] = processed
        elif not _is_default(processed, spec):
            out[key] = processed
    return out


def _clean_empty(value: Any) -> Any:
    """The a2a-sdk signer's pass: drop "", [], {} and null, recursively."""
    if isinstance(value, dict):
        cleaned = {k: c for k, v in value.items() if (c := _clean_empty(v)) is not None}
        return cleaned or None
    if isinstance(value, list):
        cleaned = [c for v in value if (c := _clean_empty(v)) is not None]
        return cleaned or None
    if value == "" or value is None:
        return None
    return value


def canonical_payload(card: dict[str, Any], form: str) -> dict[str, Any]:
    body = {k: v for k, v in card.items() if k != "signatures"}
    if form == "raw":
        return body
    root = _schema()["root"]
    if form == "spec":
        return _walk_message(body, root, keep_required=True)
    if form == "proto":
        return _walk_message(body, root, keep_required=True, unknown=[])
    if form == "sdk":
        return _clean_empty(_walk_message(body, root, keep_required=False, unknown=[])) or {}
    raise ValueError(f"unknown canonical form {form!r}")


def fields_outside_proto(card: dict[str, Any]) -> list[str]:
    """Paths of the card's fields the A2A 1.0 proto does not define."""
    unknown: list[str] = []
    body = {k: v for k, v in card.items() if k != "signatures"}
    _walk_message(body, _schema()["root"], keep_required=True, unknown=unknown)
    return unknown


# --------------------------------------------------------------------------
# RFC 8785 (JCS)
# --------------------------------------------------------------------------


def _jcs_number(value: float) -> str:
    if isinstance(value, bool):
        raise TypeError("bool is not a number")
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        raise ValueError("JCS has no form for NaN or Infinity")
    if value == int(value) and abs(value) < 1e21:
        return str(int(value))
    text = repr(value)
    # ECMAScript writes exponents without zero padding and with a sign.
    if "e" in text:
        mantissa, exponent = text.split("e")
        sign = "-" if exponent.startswith("-") else "+"
        text = f"{mantissa}e{sign}{exponent.lstrip('+-').lstrip('0') or '0'}"
    return text


def jcs(value: Any) -> str:
    """Serialize ``value`` per RFC 8785: sorted keys (by UTF-16 code
    units), no whitespace, ECMAScript number and string forms."""
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    if isinstance(value, (int, float)):
        return _jcs_number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(jcs(v) for v in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value, key=lambda k: k.encode("utf-16-be"))
        return "{" + ",".join(f"{jcs(k)}:{jcs(value[k])}" for k in keys) + "}"
    raise TypeError(f"cannot canonicalize {type(value).__name__}")


# --------------------------------------------------------------------------
# Keys and verification
# --------------------------------------------------------------------------


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class KeyUnavailable(Exception):
    """No key could be found for a signature; the check can't run."""


async def _load_jwks(source: str) -> dict[str, Any]:
    text = source.strip()
    if text.startswith("{"):
        return json.loads(text)
    if text.startswith(("http://", "https://")):
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            resp = await client.get(text)
        if resp.status_code != 200:
            raise KeyUnavailable(f"{text} answered HTTP {resp.status_code}")
        return resp.json()
    return json.loads(Path(text).read_text(encoding="utf-8"))


def _find_key(jwks: Any, kid: str) -> Optional[dict[str, Any]]:
    keys = jwks.get("keys") if isinstance(jwks, dict) else None
    if not isinstance(keys, list):
        return None
    return next((k for k in keys if isinstance(k, dict) and k.get("kid") == kid), None)


@dataclass
class KeyStore:
    """Trusted keys first, then whatever a signature's ``jku`` names."""

    trusted_source: Optional[str] = field(default_factory=lambda: os.environ.get(CARD_JWKS_ENV))
    _cache: dict[str, Any] = field(default_factory=dict)

    async def _jwks(self, source: str) -> Any:
        if source not in self._cache:
            try:
                self._cache[source] = await _load_jwks(source)
            except KeyUnavailable:
                raise
            except (httpx.HTTPError, OSError, ValueError) as exc:
                raise KeyUnavailable(f"could not read keys from {source}: {exc}") from exc
        return self._cache[source]

    async def key_for(self, kid: str, jku: Optional[str]) -> tuple[dict[str, Any], str]:
        if self.trusted_source:
            key = _find_key(await self._jwks(self.trusted_source), kid)
            if key is not None:
                return key, "trusted key store"
        if jku:
            key = _find_key(await self._jwks(jku), kid)
            if key is not None:
                return key, f"jku {jku}"
            raise KeyUnavailable(f"no key with kid {kid!r} at {jku}")
        if self.trusted_source:
            raise KeyUnavailable(f"no key with kid {kid!r} in the trusted key store")
        raise KeyUnavailable(
            "the signature names no jku and no trusted key was given (--card-jwks)"
        )


def verify_jws(
    protected: str, payload: bytes, signature: str, jwk: dict[str, Any], alg: str
) -> bool:
    import jwt
    from jwt.exceptions import PyJWTError

    token = f"{protected}.{b64url_encode(payload)}.{signature}"
    try:
        key = jwt.PyJWK(jwk, algorithm=alg)
        jwt.api_jws.PyJWS().decode_complete(token, key=key, algorithms=[alg])
    except (PyJWTError, ValueError, TypeError, binascii.Error):
        return False
    return True
