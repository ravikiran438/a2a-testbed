# Python a2a-sdk client probe

Runs the SDK-neutral client cases in [`../client-cases.json`](../client-cases.json)
against the official Python `a2a-sdk` client and reports, case by case,
which binding, URL and tenant the client used, and whether that follows
A2A 1.0 §8.3.2 (Client Protocol Selection):

1. select the first transport the client supports, in card order;
2. prefer earlier entries when several are supported;
3. use the URL of the selected entry;
4. send exactly the selected entry's `tenant`, or none.

Each case hands an AgentCard to `ClientFactory.create`, then sends one
message through an in-memory httpx transport that records the request and
answers like an agent. Nothing is started and nothing leaves the process.
Cases marked `"observe": true` have no spec verdict; their behavior is
recorded for comparison across SDKs.

```bash
uv run python probes/python-a2a-client/run_probe.py \
  --json client-report.json --markdown client-report.md
```

Exit code 0 when every judged case follows the spec, 1 otherwise. The
[client report card](../../docs/client-report-card.md) collects the results,
and `.github/workflows/client-report-card.yml` re-runs them weekly against
the newest `a2a-sdk` release.

Other SDKs join by running the same `client-cases.json` with their own
client: a probe folder next to this one that prints the same Markdown table.
