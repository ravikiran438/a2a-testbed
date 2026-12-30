# A2A client report card

How A2A client libraries pick an interface from an AgentCard and address
it, measured against A2A 1.0 §8.3.2 (Client Protocol Selection). Clients
MUST select the first supported transport in card order, use the URL of
the selected entry, and send exactly its `tenant`.

The cases are SDK-neutral ([`probes/client-cases.json`](../probes/client-cases.json));
each SDK runs them with its real client against an in-memory transport.
The weekly `Client report card` workflow re-runs them against the newest
releases and puts the table in its job summary.

## a2a-sdk (Python) 1.4.1: 10/10 cases follow §8.3.2

| Case | Rule | Situation | Client did | Verdict |
|---|---|---|---|---|
| S01 | §8.3.2 (1), (3) | One JSON-RPC interface | JSON-RPC at the card's URL | ✅ |
| S02 | §8.3.2 (2) | Card prefers HTTP+JSON; client supports both | HTTP+JSON | ✅ |
| S03 | §8.3.2 (2) | Card prefers JSON-RPC; client supports both | JSON-RPC | ✅ |
| S04 | §8.3.2 (1) | First entry is gRPC, which the client lacks | JSON-RPC (the next entry) | ✅ |
| S05 | §8.3.2 (1) | First entry is a custom binding URI | JSON-RPC (the next entry) | ✅ |
| S06 | §8.3.2 (3) | Interface on another host than the card | The interface's host | ✅ |
| S07 | §8.3.2 (4) | JSON-RPC entry with a tenant | Sent the tenant | ✅ |
| S08 | §8.3.2 (4) | HTTP+JSON entry with a tenant | Sent the tenant (as a path segment and in the body) | ✅ |
| S09 | §8.3.2 (2), (4) | Two JSON-RPC entries with different tenants | The first entry and its tenant | ✅ |
| S10 | not specified | Binding written as `"jsonrpc"` | Refused: no compatible transport | ℹ️ |
| S11 | client choice | A 0.3 entry listed before a 1.0 entry | Skipped the 0.3 entry and used the 1.0 one | ℹ️ |
| S12 | §8.3.2 (1) | No interface the client supports | Refused | ✅ |

The two observations are not violations. Binding names are written in
upper case throughout the spec, but it doesn't say whether clients must
accept other cases. A 1.0 client preferring the 1.0 entry over an earlier
0.3 entry is a reasonable reading of "the first *supported* transport".

## @a2a-js/sdk (JavaScript) 1.3.0: 9/10 cases follow §8.3.2

| Case | Rule | Situation | Client did | Verdict |
|---|---|---|---|---|
| S01 | §8.3.2 (1), (3) | One JSON-RPC interface | JSON-RPC at the card's URL | ✅ |
| S02 | §8.3.2 (2) | Card prefers HTTP+JSON; client supports both | HTTP+JSON | ✅ |
| S03 | §8.3.2 (2) | Card prefers JSON-RPC; client supports both | JSON-RPC | ✅ |
| S04 | §8.3.2 (1) | First entry is gRPC, which the client lacks | JSON-RPC (the next entry) | ✅ |
| S05 | §8.3.2 (1) | First entry is a custom binding URI | JSON-RPC (the next entry) | ✅ |
| S06 | §8.3.2 (3) | Interface on another host than the card | The interface's host | ✅ |
| S07 | §8.3.2 (4) | JSON-RPC entry with a tenant | Sent the tenant | ✅ |
| S08 | §8.3.2 (4) | HTTP+JSON entry with a tenant | Sent the tenant | ✅ |
| S09 | §8.3.2 (2), (4) | Two JSON-RPC entries with different tenants | **The second entry and its tenant** | ❌ |
| S10 | not specified | Binding written as `"jsonrpc"` | Accepted (binding names compared case-insensitively) | ℹ️ |
| S11 | client choice | A 0.3 entry listed before a 1.0 entry | Skipped the 0.3 entry and used the 1.0 one | ℹ️ |
| S12 | §8.3.2 (1) | No interface the client supports | Refused | ✅ |

**S09.** `ClientFactory` keeps one interface per binding, and a later entry
whose `protocolVersion` is `"1.0"` replaces an earlier one
(`createFromNormalizedAgentCard`). With two 1.0 JSON-RPC entries the client
therefore uses the last, where §8.3.2 asks for the first, and sends the
last entry's tenant. A card that lists a regional or tenant-specific
endpoint first is addressed at the wrong one.

The two SDKs differ on S10 as well: the Python client refuses
`"jsonrpc"`, the JavaScript client accepts it. The spec writes binding
names in upper case without saying whether clients must accept others.

## Other SDKs

- **Microsoft.Agents.AI.A2A (.NET)** has its own probe suite
  ([`probes/microsoft-a2a-client`](../probes/microsoft-a2a-client), 44 cases
  about its allowed-hosts and binding-preference API; see
  [microsoft-a2a-client-probes.md](microsoft-a2a-client-probes.md)). It
  joins this table once it runs `client-cases.json` too.
- **Go and Java SDKs:** not probed yet.
