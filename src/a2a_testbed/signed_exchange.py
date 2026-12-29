# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Signed challenge/response exchanges, verified as three separate findings.

A scenario-level tool, not an A2A conformance check: it lets two parties
who do not run each other's code agree on a format and on a neutral
verifier for "did the recipient really answer *this* challenge, and
correctly?". It keeps three questions apart:

- signature: the response verifies with the recipient's public key;
- binding: the signed payload names this challenge (id and digest) and
  the recipient the challenge was issued to, so a response to another
  challenge, replayed here, fails even when its answer happens to match;
- correctness: the signed answer equals the challenger's expected answer,
  which was committed to (salted SHA-256) when the challenge was issued
  and revealed only after the response was frozen.

Formats (all JSON; digests are SHA-256 over RFC 8785 canonical JSON):

    challenge = {"type": CHALLENGE_TYPE, "challengeId": str,
                 "issuedAt": ISO 8601, "recipient": str, "task": any,
                 "answerCommitment": "sha256:" + hex(sha256(jcs({"answer", "salt"})))}
    response  = flattened JWS (RFC 7515 §7.2.2): {"protected", "payload",
                 "signature"}; protected header with alg and kid; payload
                 = base64url of {"challengeId", "challengeDigest":
                 "sha256:" + hex(sha256(jcs(challenge))), "recipient",
                 "answer", "respondedAt"}
    reveal    = {"answer": any, "salt": str}
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from a2a_testbed.contracts.transport.card_signature import (
    SUPPORTED_ALGS,
    b64url_decode,
    jcs,
)

CHALLENGE_TYPE = "a2a-testbed/signed-exchange-challenge/v1"

PASS, FAIL, PENDING = "pass", "fail", "pending"


def digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(jcs(value).encode("utf-8")).hexdigest()


def new_challenge(task: Any, recipient: str, answer: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """(challenge to publish, reveal to keep until the response is frozen)."""
    reveal = {"answer": answer, "salt": secrets.token_urlsafe(24)}
    challenge = {
        "type": CHALLENGE_TYPE,
        "challengeId": str(uuid.uuid4()),
        "issuedAt": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "recipient": recipient,
        "task": task,
        "answerCommitment": digest(reveal),
    }
    return challenge, reveal


@dataclass
class Finding:
    status: str
    detail: str


@dataclass
class ExchangeReport:
    signature: Finding
    binding: Finding
    correctness: Finding
    payload: Optional[dict[str, Any]] = None
    notes: list[str] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        statuses = (self.signature.status, self.binding.status, self.correctness.status)
        if FAIL in statuses:
            return FAIL
        return PENDING if PENDING in statuses else PASS

    @property
    def exit_code(self) -> int:
        return {PASS: 0, FAIL: 1, PENDING: 3}[self.verdict]

    def to_json(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "signature": vars(self.signature),
            "binding": vars(self.binding),
            "correctness": vars(self.correctness),
            "notes": self.notes,
        }


def _find_key(jwks: Any, kid: Any) -> Optional[dict[str, Any]]:
    keys = jwks.get("keys") if isinstance(jwks, dict) else None
    return next((k for k in keys or [] if isinstance(k, dict) and k.get("kid") == kid), None)


def _check_signature(response: Any, jwks: Any) -> tuple[Finding, Optional[dict[str, Any]]]:
    import jwt
    from jwt.exceptions import PyJWTError

    if not isinstance(response, dict) or not all(
        isinstance(response.get(k), str) for k in ("protected", "payload", "signature")
    ):
        return Finding(
            FAIL, "response is not a flattened JWS (protected, payload, signature)"
        ), None
    try:
        header = json.loads(b64url_decode(response["protected"]))
        payload = json.loads(b64url_decode(response["payload"]))
    except (ValueError, UnicodeDecodeError):
        return Finding(FAIL, "protected header or payload is not base64url JSON"), None
    alg, kid = header.get("alg"), header.get("kid")
    if alg not in SUPPORTED_ALGS:
        return Finding(FAIL, f"alg {alg!r} is not an asymmetric JWS algorithm"), payload
    jwk = _find_key(jwks, kid)
    if jwk is None:
        return Finding(FAIL, f"no key with kid {kid!r} in the recipient's key set"), payload
    token = f"{response['protected']}.{response['payload']}.{response['signature']}"
    try:
        jwt.api_jws.PyJWS().decode_complete(
            token, key=jwt.PyJWK(jwk, algorithm=alg), algorithms=[alg]
        )
    except (PyJWTError, ValueError, TypeError):
        return Finding(FAIL, f"{alg} signature (kid {kid}) does not verify"), payload
    return Finding(PASS, f"{alg} signature verifies with kid {kid}"), payload


def _check_binding(challenge: dict[str, Any], payload: Optional[dict[str, Any]]) -> Finding:
    if not isinstance(payload, dict):
        return Finding(FAIL, "no readable signed payload")
    problems = []
    if payload.get("challengeId") != challenge.get("challengeId"):
        problems.append(
            f"signed challengeId {payload.get('challengeId')!r} is not this challenge's "
            f"{challenge.get('challengeId')!r}"
        )
    if payload.get("challengeDigest") != digest(challenge):
        problems.append("signed challengeDigest does not match this challenge's content")
    if payload.get("recipient") != challenge.get("recipient"):
        problems.append(
            f"signed recipient {payload.get('recipient')!r} is not the challenge's "
            f"{challenge.get('recipient')!r}"
        )
    if problems:
        return Finding(FAIL, "; ".join(problems))
    return Finding(PASS, "the signed payload names this challenge and its recipient")


def _check_correctness(
    challenge: dict[str, Any], payload: Optional[dict[str, Any]], reveal: Optional[dict[str, Any]]
) -> Finding:
    if reveal is None:
        return Finding(PENDING, "the expected answer has not been revealed yet")
    if digest(reveal) != challenge.get("answerCommitment"):
        return Finding(
            FAIL,
            "the reveal does not match the challenge's answerCommitment (the challenger's "
            "answer or salt changed after issuing)",
        )
    if not isinstance(payload, dict) or "answer" not in payload:
        return Finding(FAIL, "the signed payload has no answer")
    if jcs(payload["answer"]) != jcs(reveal["answer"]):
        return Finding(FAIL, "the signed answer differs from the expected answer")
    return Finding(PASS, "the signed answer equals the committed expected answer")


def verify_exchange(
    challenge: dict[str, Any],
    response: Any,
    jwks: Any,
    reveal: Optional[dict[str, Any]] = None,
) -> ExchangeReport:
    notes = []
    if challenge.get("type") != CHALLENGE_TYPE:
        notes.append(f"challenge type is {challenge.get('type')!r}, expected {CHALLENGE_TYPE!r}")
    signature, payload = _check_signature(response, jwks)
    if signature.status == FAIL and payload is not None:
        notes.append("binding and correctness are read from an unverified payload")
    return ExchangeReport(
        signature=signature,
        binding=_check_binding(challenge, payload),
        correctness=_check_correctness(challenge, payload, reveal),
        payload=payload,
        notes=notes,
    )
