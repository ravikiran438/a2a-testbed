# Microsoft.Agents.AI.A2A client probes: checklist and results

Probe suite: `probes/microsoft-a2a-client` (runs the real package in Docker; see its README).

| | |
|---|---|
| Client under test | `Microsoft.Agents.AI.A2A 1.29.0-rc1` (agent-framework tag `dotnet-1.29.0`, published 2026-12-07) |
| A2A .NET SDK | `A2A`, `A2A.Grpc`, `A2A.AspNetCore`, `A2A.Grpc.AspNetCore` `1.0.0-preview4` |
| Runtime | .NET 10 (`mcr.microsoft.com/dotnet/sdk:10.0`) |
| Expected outcomes | derived from the package source at those versions; each case cites the file |
| Actual outcomes | **44 of 44 match**, first run on 2026-12-25 (Podman, .NET 10.0.16). Every message round trip returned the expected echo. Rerun with the container (see `probes/microsoft-a2a-client/README.md`) or the `Microsoft A2A client probes` workflow. |

44 cases. Egress is the set of hosts the client sent requests to; every connection is routed to in-process agents, so none leaves the machine.

## A. allowedHosts

| ID | Case | allowedHosts | Card interfaces | Expected (source) | Brief expected | Actual |
|---|---|---|---|---|---|---|
| A01 | Exact host match (AsAIAgent) | `agent.example.test` | JSONRPC `https://agent.example.test/jsonrpc` | created, JSONRPC; egress: agent.example.test; card unchanged | same | ✓ created (JSONRPC); egress: agent.example.test |
| A02 | Card points at a host not in the list | `other.example.test` | JSONRPC `https://agent.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| A03 | Empty list allows no hosts | `[]` | JSONRPC `https://agent.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| A04 | null allows any host (flagged: no host restriction) | `null` | JSONRPC `https://agent.example.test/jsonrpc` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| A05 | Card fetched from the registry host points elsewhere; only the registry host allowed (GetAIAgentAsync from `registry.example.test`) | `registry.example.test` | JSONRPC `https://agent.evil.test/jsonrpc` | throws `InvalidOperationException`; egress: registry.example.test | same | ✓ throws `InvalidOperationException`; egress: registry.example.test |
| A06 | Registry host not in the list does not matter; card endpoint allowed (GetAIAgentAsync from `registry.example.test`) | `agent.example.test` | JSONRPC `https://agent.example.test/jsonrpc` | created, JSONRPC; egress: registry.example.test, agent.example.test | same | ✓ created (JSONRPC); egress: registry.example.test, agent.example.test |
| A07 | Disallowed interface listed first is dropped; allowed one is used; card unchanged | `agent.example.test` | JSONRPC `https://agent.evil.test/jsonrpc`<br>JSONRPC `https://agent.example.test/jsonrpc` | created, JSONRPC; egress: agent.example.test; card unchanged | same | ✓ created (JSONRPC); egress: agent.example.test |
| A08 | Port entry matches that port | `agent.example.test:8443` | JSONRPC `https://agent.example.test:8443/jsonrpc` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| A09 | Port entry rejects the default port | `agent.example.test:8443` | JSONRPC `https://agent.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| A10 | Entry without a port allows any port | `agent.example.test` | JSONRPC `https://agent.example.test:8443/jsonrpc` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| A11 | Host case and default port are normalized | `agent.example.test:443` | JSONRPC `https://AGENT.Example.TEST/jsonrpc` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| A12a | Invalid list entry throws ArgumentException (scheme) | `https://agent.example.test` | JSONRPC `https://agent.example.test/jsonrpc` | throws `ArgumentException`; egress: none | same | ✓ throws `ArgumentException`; egress: none |
| A12b | Invalid list entry throws ArgumentException (wildcard) | `*.example.test` | JSONRPC `https://agent.example.test/jsonrpc` | throws `ArgumentException`; egress: none | same | ✓ throws `ArgumentException`; egress: none |
| A12c | Invalid list entry throws ArgumentException (path) | `agent.example.test/jsonrpc` | JSONRPC `https://agent.example.test/jsonrpc` | throws `ArgumentException`; egress: none | same | ✓ throws `ArgumentException`; egress: none |
| A12d | Invalid list entry throws ArgumentException (port out of range) | `agent.example.test:99999` | JSONRPC `https://agent.example.test/jsonrpc` | throws `ArgumentException`; egress: none | same | ✓ throws `ArgumentException`; egress: none |
| A12e | Invalid list entry throws ArgumentException (empty entry) | `""` | JSONRPC `https://agent.example.test/jsonrpc` | throws `ArgumentException`; egress: none | same | ✓ throws `ArgumentException`; egress: none |
| A13 | Suffix trick: agent.example.test.evil.test is not agent.example.test | `agent.example.test` | JSONRPC `https://agent.example.test.evil.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| A14 | Subdomains are not implied | `agent.example.test` | JSONRPC `https://sub.agent.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| A15 | Trailing dot in the card host is normalized | `agent.example.test` | JSONRPC `https://agent.example.test./jsonrpc` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| A16 | Relative URL is rejected even with null list and http opt-in (http opt-in) | `null` | JSONRPC `/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| A17 | Bracketed IPv6 with port matches | `[::1]:8443` | JSONRPC `https://[::1]:8443/jsonrpc` | created, JSONRPC; egress: ::1 | same | ✓ created (JSONRPC); egress: ::1 |
| A18 | Unbracketed IPv6 with port is read as an address, not host:port | `::1:8443` | JSONRPC `https://[::1]:8443/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| A19 | IDN entry matches the punycode host | `bücher.example.test` | JSONRPC `https://xn--bcher-kva.example.test/jsonrpc` | created, JSONRPC; egress: xn--bcher-kva.example.test | same | ✓ created (JSONRPC); egress: xn--bcher-kva.example.test |

## B. HTTPS-only

| ID | Case | allowedHosts | Card interfaces | Expected (source) | Brief expected | Actual |
|---|---|---|---|---|---|---|
| B01 | http address rejected by default | `null` | JSONRPC `http://agent.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| B02 | http address accepted with AllowAgentCardHostsInsecureHttp (http opt-in) | `null` | JSONRPC `http://agent.example.test/jsonrpc` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| B03 | http listed first is dropped; https used by default | `null` | JSONRPC `http://agent.example.test/jsonrpc`<br>JSONRPC `https://secure.example.test/jsonrpc` | created, JSONRPC; egress: secure.example.test; card unchanged | same | ✓ created (JSONRPC); egress: secure.example.test |
| B04 | http opt-in does not bypass the host list (http opt-in) | `agent.example.test` | JSONRPC `http://other.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| B05a | ftp rejected with http opt-in on (http opt-in) | `null` | JSONRPC `ftp://agent.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| B05b | ws rejected with http opt-in on (http opt-in) | `null` | JSONRPC `ws://agent.example.test/jsonrpc` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| B06 | Local development: http://localhost with opt-in and localhost allowed (http opt-in) | `localhost` | JSONRPC `http://localhost:8080/jsonrpc` | created, JSONRPC; egress: localhost | same | ✓ created (JSONRPC); egress: localhost |

## C. gRPC and binding selection

| ID | Case | allowedHosts | Card interfaces | Expected (source) | Brief expected | Actual |
|---|---|---|---|---|---|---|
| C01 | gRPC first in card, A2A.Grpc not registered: error, no fallback (PreferredBindings GRPC, JSONRPC; A2A.Grpc not registered) | `null` | GRPC `https://grpc.agent.test`<br>JSONRPC `https://agent.example.test/jsonrpc` | throws `A2AException`; egress: none | fallback or clear error | ✓ throws `A2AException`; egress: none |
| C02 | JSON-RPC first in card, A2A.Grpc not registered: JSON-RPC used (PreferredBindings GRPC, JSONRPC; A2A.Grpc not registered) | `null` | JSONRPC `https://agent.example.test/jsonrpc`<br>GRPC `https://grpc.agent.test` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| C03 | gRPC first in card, gRPC preferred: gRPC selected (PreferredBindings GRPC, JSONRPC) | `null` | GRPC `https://grpc.agent.test`<br>JSONRPC `https://agent.example.test/jsonrpc` | created, GRPC; egress: grpc.agent.test | same | ✓ created (GRPC); egress: grpc.agent.test |
| C04 | JSON-RPC first in card, PreferredBindings gRPC-first: card order wins (PreferredBindings GRPC, JSONRPC) | `null` | JSONRPC `https://agent.example.test/jsonrpc`<br>GRPC `https://grpc.agent.test` | created, JSONRPC; egress: agent.example.test | GRPC selected (PreferredBindings gRPC-first) | ✓ created (JSONRPC); egress: agent.example.test |
| C05 | JSON-RPC first in card, only GRPC preferred: gRPC selected (PreferredBindings GRPC) | `null` | JSONRPC `https://agent.example.test/jsonrpc`<br>GRPC `https://grpc.agent.test` | created, GRPC; egress: grpc.agent.test | same | ✓ created (GRPC); egress: grpc.agent.test |
| C06 | gRPC-only card with an https:// address (PreferredBindings GRPC) | `grpc.agent.test` | GRPC `https://grpc.agent.test` | created, GRPC; egress: grpc.agent.test | same | ✓ created (GRPC); egress: grpc.agent.test |
| C07 | gRPC-only card with the spec's host:port address (PreferredBindings GRPC) | `null` | GRPC `grpc.agent.test:443` | throws `InvalidOperationException`; egress: none | gRPC-only card passes | ✓ throws `InvalidOperationException`; egress: none |
| C08 | gRPC on a disallowed host fails before any call (PreferredBindings GRPC) | `agent.example.test` | GRPC `https://grpc.evil.test` | throws `InvalidOperationException`; egress: none | same | ✓ throws `InvalidOperationException`; egress: none |
| C09 | gRPC disallowed, HTTP+JSON allowed: falls back to HTTP+JSON (PreferredBindings GRPC, HTTP+JSON) | `agent.example.test` | GRPC `https://grpc.evil.test`<br>HTTP+JSON `https://agent.example.test/rest` | created, HTTP+JSON; egress: agent.example.test | same | ✓ created (HTTP+JSON); egress: agent.example.test |
| C10a | Same message over JSON-RPC | `agent.example.test` | JSONRPC `https://agent.example.test/jsonrpc` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| C10b | Same message over HTTP+JSON | `agent.example.test` | HTTP+JSON `https://agent.example.test/rest` | created, HTTP+JSON; egress: agent.example.test | same | ✓ created (HTTP+JSON); egress: agent.example.test |
| C10c | Same message over gRPC (PreferredBindings GRPC) | `grpc.agent.test` | GRPC `https://grpc.agent.test` | created, GRPC; egress: grpc.agent.test | same | ✓ created (GRPC); egress: grpc.agent.test |
| C11 | Default PreferredBindings with JSON-RPC listed before HTTP+JSON: card order wins | `null` | JSONRPC `https://agent.example.test/jsonrpc`<br>HTTP+JSON `https://agent.example.test/rest` | created, JSONRPC; egress: agent.example.test | same | ✓ created (JSONRPC); egress: agent.example.test |
| C12 | Card with no interfaces: rejected by the SDK factory, not the host filter | `null` | none | throws `A2AException`; egress: none | same | ✓ throws `A2AException`; egress: none |

## Where the run and the brief disagree

- **C04, C11: binding selection follows the card's order** (confirmed by the run). `A2AClientFactory.Create` turns `PreferredBindings` into a set and walks the card's interfaces in declared order, taking the first whose binding is in the set (A2A `src/A2A/Client/A2AClientFactory.cs`; the SDK's own test `Create_PreferJsonRpc_ReturnsHttpWhenAgentListsHttpFirst`). The brief expected gRPC-first `PreferredBindings` to select gRPC.
- **C07: a gRPC address in the spec's `hostname:port` form is always dropped** (confirmed by the run). The RC filter keeps only absolute `https` (or opted-in `http`) URLs (`AgentCardExtensions.IsAllowedAddress`); A2A PR #1997 specifies `hostname:port` for gRPC. The brief expected a gRPC-only card to pass.
- **C01: no fallback when gRPC is unregistered** (confirmed by the run). The first card interface whose binding is preferred but has no registered client ends selection with an `A2AException`, even when a later interface would work.
