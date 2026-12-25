# Microsoft.Agents.AI.A2A client probes

Runs the real [Microsoft.Agents.AI.A2A](https://www.nuget.org/packages/Microsoft.Agents.AI.A2A)
client, not a model of it, and checks how it treats agent cards: the
`allowedHosts` list, https-only addresses, and protocol binding selection
including gRPC.

Each probe builds an agent card, creates the client with `AsAIAgent` or
`A2ACardResolver.GetAIAgentAsync`, sends one message when creation succeeds,
and records the outcome, exception, selected binding, reply, every request
the client attempted, and whether the card passed in was changed.

The agents it talks to run in the same process, built on the A2A .NET SDK
(`A2A.AspNetCore`, `A2A.Grpc.AspNetCore`): one echo agent over JSON-RPC,
HTTP+JSON and gRPC. Cards name hosts under the reserved `.test` TLD. The
client's connection callback routes those hosts and `localhost` to the
in-process agents and refuses everything else, so no probe can reach the
network. The self-signed certificate is accepted by the probe client only.

## Run

Needs Docker or Podman; no .NET toolchain. From the repo root:

```sh
docker build -t a2a-testbed/microsoft-a2a-probe probes/microsoft-a2a-client
docker run --rm -v "$PWD/probes/microsoft-a2a-client/out:/out" a2a-testbed/microsoft-a2a-probe
```

With Podman, use the same commands with `podman`. On macOS, start the VM
first (`podman machine start`) and mount a folder under your home
directory, which is the only one the VM shares by default:

```sh
podman build -t a2a-testbed/microsoft-a2a-probe probes/microsoft-a2a-client
mkdir -p ~/a2a-probe-out
podman run --rm -v ~/a2a-probe-out:/out a2a-testbed/microsoft-a2a-probe
```

To test the newest published releases instead of the pinned ones, add
`--build-arg MAF_VERSION="*-*" --build-arg A2A_VERSION="*-*"` to the build.

With [just](https://github.com/casey/just): `just probe-microsoft-a2a`
(`CONTAINER_ENGINE=podman just probe-microsoft-a2a` for Podman;
`just probe-microsoft-a2a "*-*" "*-*"` for the newest releases).

With a .NET 10 SDK instead of a container: `dotnet run --project probes/microsoft-a2a-client -- --out out`.

Results: `out/results.md` (table) and `out/results.json` (every field). Exit
code 0 when every case matches `cases.json`, 1 when any case differs, 2 when
the harness itself failed.

In CI, `.github/workflows/microsoft-a2a-probe.yml` runs the pinned versions
on changes to this folder, and the newest versions weekly and on demand. A
failing `latest` run means a release changed behavior; the job summary lists
which cases.

## Cases

`cases.json` holds every case: the card's interfaces, `allowedHosts`
(`null` allows any host, `[]` none), the http opt-in, `PreferredBindings`,
and the expected outcome. Each expectation cites the source it comes from.
`briefExpectation` marks cases where the original brief for this suite
expected something else; the probe result settles it.

gRPC client registration (`A2AGrpcClientRegistration.Register()`) is
process-wide and permanent, so cases with `"grpcRegistered": false` run
before it is called.

To add a case, append it to `cases.json`. `tests/unit/test_microsoft_a2a_probe_cases.py`
checks the file is well formed without a .NET toolchain.

## Versions

Pinned in `MicrosoftA2AProbe.csproj` (`MafVersion`, `A2AVersion`) and the
workflow's defaults. When a new release is adopted, update both, run the
probes, and update any expectations the release deliberately changed.
