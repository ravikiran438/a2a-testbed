"""Signed challenge/response exchanges (a2a_testbed.signed_exchange):
signature, binding and correctness are judged separately, so a replayed
response that happens to carry the right answer still fails binding."""

from __future__ import annotations

import base64
import json

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519
from typer.testing import CliRunner

from a2a_testbed.cli.main import app
from a2a_testbed.signed_exchange import digest, new_challenge, verify_exchange

RECIPIENT = "https://recipient.example.test/.well-known/agent-card.json"
TASK = {"kind": "finite-lookup", "table": {"a": 3, "b": 7, "c": 3}, "query": "a"}

KEY = ed25519.Ed25519PrivateKey.generate()
JWKS = {
    "keys": [
        dict(json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(KEY.public_key())), kid="recipient-1")
    ]
}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def respond(challenge: dict, answer, *, recipient: str = RECIPIENT, key=KEY) -> dict:
    payload = {
        "challengeId": challenge["challengeId"],
        "challengeDigest": digest(challenge),
        "recipient": recipient,
        "answer": answer,
        "respondedAt": "2026-12-29T00:00:00Z",
    }
    protected = _b64(json.dumps({"alg": "EdDSA", "kid": "recipient-1"}).encode())
    body = _b64(json.dumps(payload).encode())
    signature = jwt.get_algorithm_by_name("EdDSA").sign(f"{protected}.{body}".encode(), key)
    return {"protected": protected, "payload": body, "signature": _b64(signature)}


def statuses(report) -> tuple[str, str, str]:
    return (report.signature.status, report.binding.status, report.correctness.status)


def test_a_correct_bound_signed_answer_passes_all_three():
    challenge, reveal = new_challenge(TASK, RECIPIENT, 3)
    report = verify_exchange(challenge, respond(challenge, 3), JWKS, reveal)
    assert statuses(report) == ("pass", "pass", "pass") and report.exit_code == 0


def test_correctness_is_pending_until_the_reveal():
    challenge, _ = new_challenge(TASK, RECIPIENT, 3)
    report = verify_exchange(challenge, respond(challenge, 3), JWKS)
    assert statuses(report) == ("pass", "pass", "pending") and report.exit_code == 3


def test_wrong_answer_fails_only_correctness():
    challenge, reveal = new_challenge(TASK, RECIPIENT, 3)
    report = verify_exchange(challenge, respond(challenge, 7), JWKS, reveal)
    assert statuses(report) == ("pass", "pass", "fail")


def test_replay_with_a_coincidentally_right_answer_fails_binding():
    # Two challenges whose answers are both 3: a valid response to the
    # first, presented for the second, is signed and "correct" but bound
    # to the wrong challenge.
    first, _ = new_challenge(TASK, RECIPIENT, 3)
    second, reveal = new_challenge(dict(TASK, query="c"), RECIPIENT, 3)
    report = verify_exchange(second, respond(first, 3), JWKS, reveal)
    assert statuses(report) == ("pass", "fail", "pass")
    assert "challengeId" in report.binding.detail


def test_response_naming_another_recipient_fails_binding():
    challenge, reveal = new_challenge(TASK, RECIPIENT, 3)
    report = verify_exchange(
        challenge, respond(challenge, 3, recipient="someone-else"), JWKS, reveal
    )
    assert statuses(report) == ("pass", "fail", "pass")


def test_tampered_payload_fails_the_signature():
    challenge, reveal = new_challenge(TASK, RECIPIENT, 3)
    response = respond(challenge, 7)
    payload = json.loads(base64.urlsafe_b64decode(response["payload"] + "=="))
    response["payload"] = _b64(json.dumps(dict(payload, answer=3)).encode())
    report = verify_exchange(challenge, response, JWKS, reveal)
    assert report.signature.status == "fail" and report.verdict == "fail"
    assert report.notes == ["binding and correctness are read from an unverified payload"]


def test_a_key_outside_the_recipients_set_fails_the_signature():
    challenge, reveal = new_challenge(TASK, RECIPIENT, 3)
    response = respond(challenge, 3, key=ed25519.Ed25519PrivateKey.generate())
    assert verify_exchange(challenge, response, JWKS, reveal).signature.status == "fail"


def test_a_changed_reveal_is_caught_by_the_commitment():
    challenge, reveal = new_challenge(TASK, RECIPIENT, 3)
    report = verify_exchange(challenge, respond(challenge, 7), JWKS, dict(reveal, answer=7))
    assert report.correctness.status == "fail" and "answerCommitment" in report.correctness.detail


def test_cli_round_trip(tmp_path):
    (tmp_path / "task.json").write_text(json.dumps(TASK))
    (tmp_path / "answer.json").write_text("3")
    runner = CliRunner()
    issued = runner.invoke(
        app,
        [
            "exchange-challenge",
            str(tmp_path / "task.json"),
            "--recipient",
            RECIPIENT,
            "--answer",
            str(tmp_path / "answer.json"),
            "-o",
            str(tmp_path / "challenge.json"),
            "--reveal-out",
            str(tmp_path / "reveal.json"),
        ],
    )
    assert issued.exit_code == 0, issued.output
    challenge = json.loads((tmp_path / "challenge.json").read_text())
    (tmp_path / "response.json").write_text(json.dumps(respond(challenge, 3)))
    (tmp_path / "jwks.json").write_text(json.dumps(JWKS))
    base = ["verify-exchange", str(tmp_path / "challenge.json"), str(tmp_path / "response.json")]
    base += ["--jwks", str(tmp_path / "jwks.json")]
    pending = runner.invoke(app, base)
    assert pending.exit_code == 3, pending.output
    done = runner.invoke(app, [*base, "--reveal", str(tmp_path / "reveal.json"), "-f", "json"])
    assert done.exit_code == 0, done.output
    assert json.loads(done.output)["verdict"] == "pass"


@pytest.mark.parametrize("bad", [{}, {"protected": "x"}, "not an object"])
def test_malformed_responses_fail_the_signature(bad):
    challenge, reveal = new_challenge(TASK, RECIPIENT, 3)
    assert verify_exchange(challenge, bad, JWKS, reveal).signature.status == "fail"
