# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Transport contract: a signed AgentCard's signature actually verifies.

  Spec:    A2A 1.0 §8.4 (Agent Card Signing)
  Source:  docs/specification.md (LF AI & Data A2A repo)
  Clause:  §8.4.1: the signed payload is the card with default-valued
           fields removed by proto field presence, REQUIRED fields kept,
           and ``signatures`` excluded, canonicalized with RFC 8785.
           §8.4.2: the protected header MUST include ``alg`` and ``kid``;
           ``typ`` SHOULD be "JOSE"; ``jku`` MAY name the key set.
           §8.4.3: clients retrieve the key by ``kid``/``jku`` or from a
           trusted key store, SHOULD fetch keys over HTTPS, and SHOULD
           verify at least one signature before trusting the card.

``transport.signatures_well_formed`` checks the shape of each entry; this
contract checks the cryptography. The verdicts:

- pass: at least one signature verifies over the §8.4.1 payload.
- warn: one verifies, but only over a non-spec payload (named: fields
  outside the signature, or the a2a-sdk signer's form), or with
  ``typ`` other than "JOSE", or with a key fetched over plain http.
- skip: the card is unsigned, or no key can be found (no ``jku`` and no
  ``--card-jwks``, or the key set could not be fetched).
- fail: no signature verifies, or a header lacks ``alg``/``kid`` or uses
  an algorithm a public card can't be verified with (none, HS*).
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from a2a_testbed.contracts.base import Contract, ContractCategory
from a2a_testbed.contracts.transport.card_signature import (
    FORMS,
    SUPPORTED_ALGS,
    KeyStore,
    KeyUnavailable,
    b64url_decode,
    canonical_payload,
    fields_outside_proto,
    jcs,
    verify_jws,
)
from a2a_testbed.transport import Transport

_FORM_LABEL = {
    "sdk": "the a2a-sdk signer's form, which also drops empty REQUIRED fields",
    "raw": "the card as served, without §8.4.1 default removal",
}


def _form_note(i: int, form: str, card: dict[str, Any]) -> str:
    if form == "proto":
        names = ", ".join(fields_outside_proto(card))
        return (
            f"signatures[{i}] verifies only without the fields outside the A2A 1.0 "
            f"AgentCard ({names}): they were added after signing, so the signature "
            "does not cover them and a verifier following §8.4.1 rejects the card"
        )
    return (
        f"signatures[{i}] verifies only over {_FORM_LABEL[form]}; a verifier "
        "following §8.4.1 rejects it"
    )


def _header(entry: Any) -> dict[str, Any] | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("protected"), str):
        return None
    try:
        header = json.loads(b64url_decode(entry["protected"]))
    except (ValueError, UnicodeDecodeError):
        return None
    return header if isinstance(header, dict) else None


async def check_card_signatures(card: dict[str, Any], keys: KeyStore | None = None) -> str | None:
    """Return None (pass) or a detail string; raise AssertionError on fail."""
    signatures = card.get("signatures")
    if not isinstance(signatures, list) or not signatures:
        return "skipped — the AgentCard is unsigned (signatures are OPTIONAL, §8.4)"
    keys = keys or KeyStore()
    payloads = {form: jcs(canonical_payload(card, form)).encode("utf-8") for form in FORMS}

    problems: list[str] = []
    unavailable: list[str] = []
    verified: list[tuple[int, str, list[str]]] = []
    for i, entry in enumerate(signatures):
        header = _header(entry)
        if header is None:
            problems.append(f"signatures[{i}].protected is not a base64url JSON object")
            continue
        alg, kid, jku = header.get("alg"), header.get("kid"), header.get("jku")
        if not isinstance(alg, str) or not alg:
            problems.append(f"signatures[{i}] protected header has no alg (MUST, §8.4.2)")
            continue
        if not isinstance(kid, str) or not kid:
            problems.append(f"signatures[{i}] protected header has no kid (MUST, §8.4.2)")
            continue
        if alg not in SUPPORTED_ALGS:
            problems.append(
                f"signatures[{i}] uses alg {alg}, which a public AgentCard can't be "
                "verified with (use an asymmetric algorithm such as ES256)"
            )
            continue
        try:
            jwk, source = await keys.key_for(kid, jku if isinstance(jku, str) else None)
        except KeyUnavailable as exc:
            unavailable.append(f"signatures[{i}]: {exc}")
            continue
        form = next(
            (
                f
                for f in FORMS
                if verify_jws(
                    entry["protected"], payloads[f], str(entry.get("signature", "")), jwk, alg
                )
            ),
            None,
        )
        if form is None:
            problems.append(
                f"signatures[{i}] (kid {kid}, key from {source}) does not verify over the card"
            )
            continue
        notes: list[str] = []
        if form != "spec":
            notes.append(_form_note(i, form, card))
        if header.get("typ") != "JOSE":
            notes.append(f'signatures[{i}] typ is {header.get("typ")!r}, SHOULD be "JOSE" (§8.4.2)')
        if source.startswith("jku http://"):
            notes.append(f"signatures[{i}] key fetched over plain http; SHOULD be HTTPS (§8.4.3)")
        verified.append((i, form, notes))

    clean = [v for v in verified if not v[2]]
    if clean:
        return None
    if verified:
        return "; ".join(note for _, _, notes in verified for note in notes)
    if problems:
        raise AssertionError("; ".join(problems + unavailable))
    return "skipped — no key to verify with: " + "; ".join(unavailable)


def make_agent_card_signature_verifies_contract(transport: Transport, agent_url: str) -> Contract:
    async def verify() -> str | None:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(agent_url.rstrip("/") + transport.card_endpoint_path())
        assert resp.status_code == 200
        card = json.loads(resp.text)
        if not isinstance(card, dict):
            return "skipped — the AgentCard is not a JSON object"
        return await check_card_signatures(card)

    return Contract(
        id="transport.agent_card_signature_verifies",
        description="AgentCard signatures (when present) verify over the §8.4.1 canonical payload",
        category=ContractCategory.TRANSPORT,
        verify_fn=verify,
    )
