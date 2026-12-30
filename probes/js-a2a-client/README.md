# JavaScript @a2a-js/sdk client probe

The JavaScript twin of [`../python-a2a-client`](../python-a2a-client): runs the
SDK-neutral client cases in [`../client-cases.json`](../client-cases.json)
against the official `@a2a-js/sdk` client and reports which binding, URL and
tenant the client used, and whether that follows A2A 1.0 §8.3.2.

Each case's AgentCard goes to `ClientFactory.createFromAgentCard`, configured
with the transport factories the case lists (`clientBindings`, JSON-RPC when
omitted); the client then sends one message through a recording `fetch` that
answers like an agent. Nothing is started and nothing leaves the process.

```bash
cd probes/js-a2a-client
npm ci
node run_probe.mjs --json client-report.json --markdown client-report.md
```

Exit code 0 when every judged case follows the spec, 1 otherwise. Results are
in the [client report card](../../docs/client-report-card.md).
