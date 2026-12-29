# Signed exchanges: signature, binding and correctness, judged apart

A format and a neutral verifier for experiments in which one party issues
a challenge, an independently operated recipient answers it, and anyone
can check the result without running either party's code. It was written
for cross-runtime experiments such as the one proposed in
[discussion #3](https://github.com/ravikiran438/a2a-testbed/discussions/3).

It is not an A2A conformance check. A passing exchange shows that one
recipient answered one challenge correctly and signed it; it says nothing
about A2A conformance or about interoperability in general.

## Three findings, kept separate

| Finding | Passes when | What it rules out |
|---|---|---|
| **signature** | The response is a valid JWS from a key in the recipient's published key set | Tampering, and answers from someone else |
| **binding** | The signed payload names this challenge (its id *and* the digest of its content) and the recipient it was issued to | Replay: a response to another challenge, presented here, fails even when its answer happens to be right |
| **correctness** | The signed answer equals the expected answer the challenger committed to when issuing the challenge | Wrong answers, and a challenger changing the expected answer afterwards |

Correctness stays `pending` until the challenger reveals the expected
answer, which it does only after the recipient's response is frozen.
Until then, nobody but the challenger knows the answer, and the
commitment proves it was fixed in advance.

The control suggested in the discussion works as-is: issue two challenges
whose answers coincide. A valid response to the first, verified against
the second, gives signature pass, **binding fail**, correctness pass.

## The flow

1. **Challenger** writes the task and the expected answer, then issues
   the challenge:

   ```bash
   a2a-testbed exchange-challenge task.json \
     --recipient https://recipient.example/.well-known/agent-card.json \
     --answer answer.json -o challenge.json --reveal-out reveal.json
   ```

   It publishes `challenge.json` and keeps `reveal.json` private.
2. **Recipient** reads the challenge with its own tooling, signs a
   response (format below) and publishes it with its public key set.
3. **Challenger** publishes `reveal.json` once the response is frozen.
4. **Anyone** verifies:

   ```bash
   a2a-testbed verify-exchange challenge.json response.json \
     --jwks recipient-keys.json --reveal reveal.json
   ```

   Exit code 0 when all three pass, 1 when any fails, 3 while
   correctness is pending. `-f json` prints the three findings as JSON.

## Formats

All digests are `"sha256:" + hex(SHA-256(bytes))` over the
[RFC 8785](https://www.rfc-editor.org/rfc/rfc8785) canonical JSON of the
value, so any language with a JCS library computes the same digest.

**Challenge** (published by the challenger):

```json
{
  "type": "a2a-testbed/signed-exchange-challenge/v1",
  "challengeId": "6f1c...",
  "issuedAt": "2026-12-29T12:00:00Z",
  "recipient": "https://recipient.example/.well-known/agent-card.json",
  "task": { "kind": "finite-lookup", "table": { "a": 3, "b": 7 }, "query": "a" },
  "answerCommitment": "sha256:<digest of the reveal>"
}
```

`task` is free-form JSON; the two parties agree on its meaning.

**Response** (published by the recipient): a JWS in the flattened JSON
serialization ([RFC 7515 §7.2.2](https://www.rfc-editor.org/rfc/rfc7515#section-7.2.2)),
signed with an asymmetric algorithm (`EdDSA` with Ed25519, `ES256`, ...;
the protected header names `alg` and the `kid` of the key):

```json
{ "protected": "<base64url header>", "payload": "<base64url payload>", "signature": "<base64url>" }
```

The payload, before base64url, is:

```json
{
  "challengeId": "<the challenge's challengeId>",
  "challengeDigest": "sha256:<digest of the whole challenge object>",
  "recipient": "<the challenge's recipient>",
  "answer": 3,
  "respondedAt": "2026-12-29T12:05:00Z"
}
```

The signature covers the payload bytes as sent, so the payload itself
needs no canonicalization; only `challengeDigest` does. Mainstream JOSE
libraries produce this form directly (for example a "flattened sign"
call).

**Key set**: the recipient's public keys as a JWKS
(`{"keys": [{"kty": "OKP", "crv": "Ed25519", "x": "...", "kid": "..."}]}`).

**Reveal** (published by the challenger after the response is frozen):
`{"answer": <expected answer>, "salt": "<random string>"}`. Its digest must
equal the challenge's `answerCommitment`; the salt keeps a small answer
space from being guessed from the commitment.

## Mapping onto an A2A agent

When the recipient is an A2A agent, `recipient` can be its AgentCard URL
and the key set the JWKS its card signatures use, so the identity that
signs the response is the one the card advertises. The challenge can
travel as an ordinary A2A message (a `data` part holding the challenge
JSON) and the response as an artifact holding the JWS. None of this is
required: the verifier only needs the four files.
