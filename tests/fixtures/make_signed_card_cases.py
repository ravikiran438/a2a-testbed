# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Regenerate the signed-card cases in card_verdicts.json.

Signatures need a private key, and a fixture should not carry one, so
this script makes fresh throwaway keys on every run, signs the cases,
and stores only the public JWKS (``trustedJwks``) next to them. The
expected verdicts are written here by hand: they are the claim the CLI
and the browser are both held to.

    uv run python tests/fixtures/make_signed_card_cases.py
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

from a2a_testbed.contracts.transport.card_signature import (
    b64url_encode,
    canonical_payload,
    jcs,
)

FIXTURE = Path(__file__).with_name("card_verdicts.json")
VERIFIES = "transport.agent_card_signature_verifies"

KEYS = {
    "ec-1": ("ES256", ec.generate_private_key(ec.SECP256R1())),
    "ed-1": ("EdDSA", ed25519.Ed25519PrivateKey.generate()),
    "rsa-1": ("PS256", rsa.generate_private_key(public_exponent=65537, key_size=2048)),
}
# Signs with a key that is not in trustedJwks.
STRANGER = ec.generate_private_key(ec.SECP256R1())


def public_jwk(kid: str, alg: str, key) -> dict:
    algo = jwt.get_algorithm_by_name(alg)
    jwk = json.loads(algo.to_jwk(key.public_key()))
    jwk["kid"] = kid
    return jwk


def sign(
    card: dict,
    *,
    kid: str = "ec-1",
    form: str = "spec",
    header: dict | None = None,
    key=None,
    alg: str | None = None,
) -> dict:
    alg = alg or KEYS[kid][0] if kid in KEYS else alg or "ES256"
    key = key if key is not None else KEYS[kid][1]
    protected = header if header is not None else {"alg": alg, "typ": "JOSE", "kid": kid}
    protected_b64 = b64url_encode(json.dumps(protected, separators=(",", ":")).encode())
    payload = jcs(canonical_payload(card, form)).encode()
    signing_input = f"{protected_b64}.{b64url_encode(payload)}".encode()
    algo = jwt.get_algorithm_by_name(protected.get("alg") or alg)
    signature = algo.sign(
        signing_input, algo.prepare_key(key) if isinstance(key, (bytes, str)) else key
    )
    return {"protected": protected_b64, "signature": b64url_encode(signature)}


def with_sigs(card: dict, *sigs: dict) -> dict:
    out = copy.deepcopy(card)
    out["signatures"] = list(sigs)
    return out


def main() -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cases = [c for c in data["cases"] if not c["id"].startswith("signed_")]
    valid = next(c for c in cases if c["id"] == "valid_1_0")
    base, base_expect = valid["card"], valid["expect"]

    def case(cid: str, title: str, card: dict, verdict: str, **overrides: str) -> dict:
        expect = dict(base_expect, **{VERIFIES: verdict})
        expect.update({f"transport.{k}": v for k, v in overrides.items()})
        return {"id": cid, "title": title, "card": card, "expect": expect}

    tampered = with_sigs(base, sign(base))
    tampered["name"] = "Someone else"
    # What the a2a-sdk's dual-version server serves: a 1.0 card signed,
    # then given the 0.3 top-level fields.
    late_fields = with_sigs(base, sign(base))
    late_fields.update(
        url=base["supportedInterfaces"][0]["url"],
        preferredTransport="JSONRPC",
        protocolVersion="0.3.0",
    )
    empty_desc = dict(copy.deepcopy(base), skills=[dict(base["skills"][0], description="")])
    signed = [
        case(
            "signed_es256",
            "ES256 signature over the §8.4.1 payload",
            with_sigs(base, sign(base)),
            "pass",
        ),
        case("signed_eddsa", "Ed25519 signature", with_sigs(base, sign(base, kid="ed-1")), "pass"),
        case("signed_ps256", "RSA-PSS signature", with_sigs(base, sign(base, kid="rsa-1")), "pass"),
        case("signed_tampered", "card changed after signing", tampered, "fail"),
        case(
            "signed_key_rotation",
            "one stale signature, one valid one",
            with_sigs(base, sign(base, kid="ec-1", key=STRANGER), sign(base, kid="ed-1")),
            "pass",
        ),
        case(
            "signed_then_fields_added",
            "0.3 top-level fields added after signing, as a dual-version a2a-sdk server does",
            late_fields,
            "warn",
        ),
        case(
            "signed_sdk_form",
            "signed over the a2a-sdk form, which drops an empty REQUIRED field",
            with_sigs(empty_desc, sign(empty_desc, form="sdk")),
            "warn",
            # The empty skill description is a finding of its own.
            agent_card_skill_attributes="fail",
        ),
        case(
            "signed_typ_jwt",
            'protected header typ is "JWT", not "JOSE"',
            with_sigs(base, sign(base, header={"alg": "ES256", "typ": "JWT", "kid": "ec-1"})),
            "warn",
        ),
        case(
            "signed_hs256",
            "HS256: a shared secret can't verify a public card",
            with_sigs(
                base,
                sign(
                    base,
                    header={"alg": "HS256", "typ": "JOSE", "kid": "hmac"},
                    key=b"0123456789abcdef0123456789abcdef",
                ),
            ),
            "fail",
        ),
        case(
            "signed_missing_kid",
            "protected header without kid",
            with_sigs(base, sign(base, header={"alg": "ES256", "typ": "JOSE"})),
            "fail",
        ),
        case(
            "signed_unknown_kid",
            "kid not in the trusted keys and no jku",
            with_sigs(base, sign(base, kid="elsewhere", key=STRANGER, alg="ES256")),
            "skip",
        ),
    ]
    data["trustedJwks"] = {"keys": [public_jwk(kid, alg, key) for kid, (alg, key) in KEYS.items()]}
    data["cases"] = cases + signed
    FIXTURE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(signed)} signed cases")


if __name__ == "__main__":
    main()
