# Changelog

All notable changes to this project are documented here. The format is based
on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
aims to follow [Semantic Versioning](https://semver.org/) (pre-1.0: minor
versions may include breaking changes).

## [Unreleased]

### Added

- **The client report card covers the JavaScript SDK.** A probe runs the
  shared client cases against `@a2a-js/sdk` 1.3.0 through a recording
  `fetch`; it follows §8.3.2 in 9 of 10 judged cases. With two A2A 1.0
  entries for one binding it uses the last instead of the first (and that
  entry's tenant). The weekly workflow runs it against the pinned and the
  newest release.
- **Contracts name the A2A TCK requirements they cover.** A hand-kept
  mapping (`contracts/tck_mapping.json`, with a snapshot of the TCK's 133
  requirements at commit 5e6f37c) links 58 of the 66 contracts to the
  54 TCK requirements they cover in whole or in part. Reports carry the
  ids (`tck` in `results.json` and in each SARIF rule), and
  docs/tck-mapping.md lists both directions, including the TCK
  requirements no contract covers yet.
- **The Action compares its verdicts with the TCK's.** With `tck: true`
  and a sweep, the job summary adds where the two agree and where only one
  of them fails, and `tck/diff.json` holds the rows. A weekly `TCK
  comparison` workflow runs both against the hosted reference agents.

### Fixed

- `tck-level: ""` now runs every TCK level, as documented; it ran only
  MUST requirements.

## [0.4.0a1] — 2026-12-29

### Fixed

- **`a2a-testbed version` works.** It failed with an ImportError in every
  earlier release (the package had no `__version__`); it now prints the
  installed version, and `a2a_testbed.__version__` is set.

### Changed

- **The website leads with the CI gate.** The homepage headline is now "The CI
  gate for A2A agents"; the GitHub Action section, with the new binding,
  signature, TCK, MCP and badge options, follows the hero, and the
  simulator, ACS governance and AG-UI material moves under "Explore".

### Added

- **Signed exchanges, verified as three separate findings.** New
  `exchange-challenge` and `verify-exchange` commands, with
  docs/signed-exchange.md, for experiments in which a challenger commits
  to an expected answer (salted SHA-256), an independent recipient
  returns a flattened JWS over the challenge id, the challenge digest
  (RFC 8785), its identity and its answer, and anyone can verify
  signature, binding and correctness apart. A replayed response with a
  coincidentally right answer fails binding only. Prompted by discussion
  #3; it is a scenario tool, not an A2A conformance check.
- **gRPC agents can be swept.** `--binding grpc` (or `auto` with a card
  that offers only gRPC) calls the `A2AService` with the a2a-sdk's stubs
  (A2A 1.0 §10), with `a2a-version` sent as metadata and errors read from
  the `google.rpc.Status` trailer's `ErrorInfo`, so the existing contracts
  apply. The JSON-RPC and SSE-specific rules skip, and the new
  `transport.grpc_error_info` checks the §10.6 error format. Needs the new
  `grpc` extra (`pip install 'a2a-testbed[grpc]'`); the Action installs
  it. The oracle matrix gains two cells served by the a2a-sdk's own gRPC
  server. They record one a2a-sdk failure: its gRPC handler never checks
  `A2A-Version`, so a request for version 99.0 is processed instead of
  refused (§3.6.2); its JSON-RPC and REST servers do refuse it.
- **Client report card.** SDK-neutral client cases
  (`probes/client-cases.json`) check how an A2A client picks an interface
  from an AgentCard (A2A 1.0 §8.3.2: first supported entry in card order,
  that entry's URL, exactly its tenant). A probe runs them against the
  Python a2a-sdk client through an in-memory transport; 1.4.1 follows the
  spec in all 10 judged cases. A weekly workflow re-runs them against the
  newest release, and `docs/client-report-card.md` collects the results.
- **The official A2A TCK and MCP conformance suite as optional Action
  stages.** `tck: true` runs the A2A TCK (a2aproject/a2a-tck, at
  `tck-ref`, on Python 3.15) against the swept agent; `mcp-url` runs
  `@modelcontextprotocol/conformance` (0.2.0 by default) against an MCP
  server, with or without an A2A sweep. Their reports land in the
  report directory (`tck/`, `mcp/`, and `mcp.xml` as JUnit), their
  results are summarized in the job summary, and their failures fail the
  step. Both suites were run end to end through the Action's script
  against local servers before release.

- **HTTP+JSON agents can be swept.** A new `--binding` option (Action
  input `binding`) chooses between JSON-RPC and the HTTP+JSON binding
  (A2A 1.0 §11). `auto`, the default, uses JSON-RPC when the AgentCard
  offers it and HTTP+JSON when that is the only binding offered, so an
  agent that serves REST only is now swept instead of failing every call.
  Calls follow the routes in a2a.proto's `google.api.http` rules, and
  errors are read from the `google.rpc.ErrorInfo` reason and compared as
  their A2A codes, so the existing contracts apply unchanged. The nine
  JSON-RPC envelope rules skip over HTTP+JSON, and two new contracts run
  there instead: `transport.rest_error_info` (§11.6 error format and the
  §5.4 HTTP status) and `transport.rest_content_type` (§11.1
  `application/a2a+json`). The oracle matrix gains two cells served by the
  a2a-sdk's own REST routes; both pass. The browser validator still
  sweeps JSON-RPC only.
- **Conformance badge.** Every run can write a shields.io endpoint file:
  any `--report` path ending in `.badge.json`, or `--format badge` on
  stdout. The Action writes one per run and exposes its path as the new
  `badge` output. The message counts the checks that apply and how many
  passed (`A2A 1.0 · 59/59`), and the color follows the CI verdict: green,
  yellow-green with deviations, yellow through the baseline, grey when
  checks went unanswered, red on failure. docs/ci.md shows how to publish
  it from a workflow. The Action self-test checks that its three runs
  give green, red and yellow badges.

- **AgentCard signatures are verified, not only shape-checked.** New
  contract `transport.agent_card_signature_verifies` (A2A 1.0 §8.4), in
  the CLI, the GitHub Action and the browser validator. It rebuilds the
  §8.4.1 payload (default values removed by proto field presence,
  REQUIRED fields kept, `signatures` excluded, RFC 8785 JCS) and checks
  each JWS against the key named by `kid`. Keys come from the new
  `--card-jwks` option (Action input `card-jwks`) or the header's `jku`.
  It passes when one signature verifies and fails on a signature that
  doesn't, a missing `alg`/`kid`, or `none`/HS* algorithms. Deviations
  are reported for `typ` other than "JOSE", a key fetched over plain
  http, and a signature that only verifies over the a2a-sdk signer's
  form (that signer also drops empty REQUIRED fields, so a §8.4.1
  verifier rejects such cards), or only without fields outside the A2A
  1.0 AgentCard, which the signature then doesn't cover. Unsigned cards,
  and cards whose key can't be found, skip.
- **The oracle matrix signs its cards with the a2a-sdk signer.** 1.0
  cells pass. Dual-version cells show a deviation: the SDK signs the 1.0
  card, then adds the 0.3 top-level `url`, `preferredTransport` and
  `protocolVersion` when serving it, so those fields (including the
  endpoint 0.3 clients use) are not covered by the signature. The SDK's
  own verifier accepts the card only because its proto parser drops
  unknown fields.
- The field rules come from the a2a-sdk's proto descriptors
  (`scripts/gen_card_canonical_schema.py`), and a test fails when they
  drift from the installed SDK. Ten signed cases (ES256, EdDSA, PS256,
  tampered, key rotation, wrong `typ`, HS256, missing `kid`, unknown key,
  SDK form) join the shared verdict file, so the CLI and the browser are
  held to the same verdicts.
- `pyjwt[crypto]` is now a direct dependency (it was already installed
  through `mcp`).

## [0.3.0a5] — 2026-12-27

### Fixed

- **`provider.url` is required when `provider` is present.** A2A 1.0
  marks both `AgentProvider` fields REQUIRED (§4.4.2); the CLI and the
  browser validator accepted a provider without a `url`. Cards that omit
  it now fail `transport.provider_well_formed`.
- **The browser validator uses the endpoint the AgentCard advertises.**
  Like the CLI since 0.3.0a4, the playground's sweeps and live scenarios
  now resolve the JSON-RPC URL from the card instead of `/a2a/v1/`, and a
  404 or 405 without a JSON-RPC envelope fails as a missing endpoint.
- **Homepage no longer scrolls sideways on phones.** Long command lines in
  the code blocks (widest in the "Gate your agent in CI" section) widened
  the page to 577px on a 375px screen, and the hero buttons did not wrap.
  Code blocks now scroll inside their own box and the buttons wrap.

### Added

- **One record of what every card check must say.**
  `tests/fixtures/card_verdicts.json` holds 23 example cards with the
  verdict of each of the 15 card contracts. The CLI
  (`tests/integration/test_card_verdicts.py`) and the browser validator
  (`playground/src/conformance/cardVerdicts.test.ts`, Vitest, run in CI)
  are both tested against it, so their rules cannot drift apart. Writing
  it found four differences, now resolved: see Changed.
- **Note on the hosted push receiver** in `docs/ci.md`: best-effort, rate
  limited; heavy CI should run its own.

- **Microsoft .NET A2A client probes** (`probes/microsoft-a2a-client`). A
  Docker-run suite of 44 cases that drives the real
  `Microsoft.Agents.AI.A2A` client (release candidate `1.29.0-rc1`)
  against in-process A2A .NET SDK agents over JSON-RPC, HTTP+JSON and
  gRPC: the `allowedHosts` list, https-only addresses with the http
  opt-in, and binding selection. Each case records the outcome, exception,
  selected binding and every request the client attempted, and is
  compared with an expectation that cites the package source. A workflow
  runs the pinned versions on changes and the newest releases weekly.
  Checklist: `docs/microsoft-a2a-client-probes.md`.

### Changed

- **`transport.version_not_supported` also checks for side effects.** An
  agent that creates a task for a request with an unsupported
  `A2A-Version` and only then answers -32009 is reported as a deviation:
  the client is told the work was not done while it was, so a retry
  duplicates it. The probe carries a fresh `contextId`, and `ListTasks`
  afterwards must show no task in that context. Agents without
  `ListTasks` pass with a note that side effects were not checked. CLI and
  browser validator both. Suggested in the project's A2A discussion thread.

- **Each card defect is reported once.** The CLI's
  `agent_card_skill_attributes` no longer repeats an empty skills list or
  duplicate skill ids (owned by `agent_card_required_fields` and
  `agent_card_skill_id_unique`), and `agent_card_supported_interfaces` no
  longer repeats an empty interface list. The browser validator now
  checks, like the CLI, that every skill has at least one tag and that
  `protocolBinding` is uppercase.
- **Hosted example agents serve JSON-RPC only where their cards say.**
  The task runner and math agent answer JSON-RPC at the root URL their
  AgentCards advertise and 404 elsewhere, including `/a2a/v1/`, so a
  client that ignores the card fails against them. a2a-testbed 0.3.0a3
  and earlier probe `/a2a/v1/`; use 0.3.0a4 or later against them.
- **GitHub Action and workflows off the deprecated Node 20 runtime.** The
  Action's `setup-uv` step moves to `astral-sh/setup-uv` v10.4.2, pinned by
  commit (setup-uv no longer publishes moving major tags), and the
  workflows to the current majors of `actions/checkout` (v7),
  `setup-python` (v7), `setup-node` (v7), `setup-go` (v7) and
  `upload-artifact` (v7), all on GitHub's Node 24 action runtime. CI
  builds and tests on Node.js 26 LTS; corepack is installed explicitly,
  since Node 25 and later no longer bundle it.
- **Playground and Cloudflare example workers on Node.js 26 LTS and
  pnpm 12.** Both declare `engines.node >=26` and `packageManager
  pnpm@12.30.1`; the workers move from npm to pnpm (lockfiles imported,
  same dependency versions). pnpm 11+ no longer reads the `pnpm` field in
  `package.json`, so the build-script allowlist moves to
  `pnpm-workspace.yaml` (`allowBuilds`). The playground takes
  `@types/node` 26.
- **Action self-test summary explains itself.** Each section says which
  test agent it runs against and the expected result, section 2's
  intended failure is labeled as such, and a closing verdict states
  whether every result was the expected one. The drift check now requires
  exactly the one intended failure.

## [0.3.0a4] — 2026-12-24

### Fixed

- **Sweeps probe the JSON-RPC endpoint the AgentCard advertises.** Every
  call went to `<url>/a2a/v1/` whatever the card said, so an agent serving
  JSON-RPC elsewhere (`/a2a`, `/rpc`) failed most transport checks against
  an endpoint it never claimed. The URL now comes from the card's
  `JSONRPC` interface (on the swept host when the card names another
  one), falls back to `/a2a/v1/` when the card lists none, and can be set
  with `--rpc-url` (Action input `rpc-url`). The header and `results.json`
  (`rpc_url`) show which endpoint was used.
- **A missing endpoint is a failure, not a refusal.** A 404 or 405 without
  a JSON-RPC envelope used to pass the not-found and capability checks as
  deviations ("rejected ... with code None"); they now fail with `no
  JSON-RPC endpoint at ...`.
- **A streaming refusal sent as an SSE frame is accepted.** An agent that
  does not advertise streaming may refuse `SendStreamingMessage` with an
  error in the first frame of an event stream (the a2a-sdk's 0.3 surface
  does). `transport.streaming_capability_consistency` read that as a
  non-JSON reply and failed the agent.
- **Missing methods read as deviations, not skips.** Contracts that cannot
  run because the agent answers -32601 for a method it should implement
  now say `not checked — agent does not implement ...` instead of
  `skipped — ...`, which contradicted the deviation they are scored as.
- **httpx capped below 1.0.** Installing with pre-releases allowed (for
  example `uvx --prerelease allow a2a-testbed`) resolved httpx
  `1.0.dev`, which drops `httpx.TimeoutException`, and every command that
  loads the contracts crashed on import. A plain `uvx a2a-testbed` or
  `pip install a2a-testbed` was not affected.

### Changed

- **Tested against a2a-sdk 1.4.1** (the lock moves from 1.2.2; the minimum
  stays 1.2.2). A2A itself is unchanged: v1.0.1 is still the latest
  release and the pinned spec.
- **Oracle matrix.** The test suite sweeps a2a-sdk agents for A2A 1.0,
  0.3 and dual-version, each as a Task agent (streaming and push on) and
  a Message-only agent (neither), at non-default paths with 404 everywhere
  else, and checks the expected result of every contract in each cell.
- **Cloudflare example workers on wrangler 4** (math agent, task runner,
  push receiver), with `@cloudflare/workers-types` 5. They need Node.js
  22 or later. Rate limiters use wrangler's `[[ratelimits]]` binding
  instead of the experimental `[[unsafe.bindings]]` form; behaviour is
  unchanged (same names, namespaces and limits).

## [0.3.0a3] — 2026-10-11

### Changed

- **GitHub Action description shortened** to fit the Marketplace's
  125-character limit, so the Action can be listed there.

### Fixed

- **The corrupt fault always changes the payload.** It shuffled the
  pattern's characters, and a shuffle can reproduce the input (1 in 60 for
  "hello"); a palindrome reversed to itself in the fallback path. The
  fault was then a silent no-op, and `test_corrupt_mutates_payload` failed
  intermittently.

### Changed

- **Website brought up to date** (a2a-testbed.com): install from PyPI, the
  CI gate (GitHub Action, `conformance`, `lint-card`, baseline) and
  extension checks on MCP servers; contract count corrected to 62; the
  a2a-tck description no longer pins it to A2A 0.3.0. `llms.txt` and the
  page's structured data follow.

## [0.3.0a2] — 2026-10-11

### Fixed

- **MCP servers inherit the full environment.** A delegate without `env:`
  was started with the MCP SDK's minimal default environment, which drops
  `HTTPS_PROXY` and the other proxy variables, so a server fetched at
  start-up (the pinned `uvx --from git+...` PACE delegate) could not reach
  GitHub behind a proxy and every check failed with "MCP server
  unavailable (Connection closed)". `env:` entries still override.

### Changed

- `examples/mcp-delegates.yaml` pins the PACE MCP server to PACE v0.2.0
  through uvx, and `examples/scenarios/extension_checks.yaml` follows its
  time-zone-aware rules (`interaction_rules.timezone`, `at` timestamps).
  The example was written against an older PACE and failed two steps on
  v0.2.0. `docs/scenarios.md` explains why delegate versions should be
  pinned.
- The real-server example test runs only with `A2A_TESTBED_REAL_MCP=1`
  (it needs uvx and network access).

## [0.3.0a1] — 2026-10-11

### Changed (breaking) — scenario extension expectations are checked

- **Fixed: extension expectations always passed.** Up to 0.2.0a1 a step's
  `acap:`, `phala:`, `nerve:` and `pace:` blocks were copied into the step
  detail and never evaluated, so a step passed whatever they asserted.
  Results from scenarios that relied on them should be re-run.
- **New schema: `expect.extensions`**, keyed by extension URI. Each check
  names a tool on that extension's MCP server, its arguments and the
  expected verdict (`ok`, `violation` or `rejected`); a URI can carry a
  list of checks. The step fails closed on a wrong verdict, an
  unconfigured URI, a missing server or tool, a dead or silent server, or
  a malformed answer. The old field names are a load error with a
  migration hint, and unknown `expect:` keys are now rejected. See
  `docs/scenarios.md`.
- **MCP delegates are configuration.** The four built-in delegates and
  `make_default_registry()` are gone; the testbed source names no
  protocol. Delegates come from a scenario's `mcp_delegates:` (file or
  inline list), `run --mcp-delegates FILE` (overrides per URI) and
  `validate --via-mcp --mcp-delegates FILE` (now required with
  `--via-mcp`). `examples/mcp-delegates.yaml` carries the four reference
  protocols. `MCPDelegate.payload_validator_tool` / `payload_arg_name`
  are now `card_validator_tool` / `card_arg_name`.
- **MCP SDK 2.x.** Error results are read from `is_error` as well as
  `isError`; under SDK 2.x the old code never saw them, so card checks
  that a server rejected with an error were not reported as failures.
- `examples/scenarios/three_party_consent.yaml` lost its unchecked
  extension blocks; `examples/scenarios/extension_checks.yaml` shows real
  checks against the PACE server.
- The release workflow only runs for full version tags (`v*.*.*`), so
  moving the Action's `v0` tag no longer starts a failing release run.

## [0.2.0a1] — 2026-10-11

### Added — Agent Control Specification (ACS) runtime governance

- **ACS module** (`a2a_testbed.acs`): manifest model, the wire-seam canonical
  input shaper mapping A2A exchanges to ACS intervention points, and a
  fail-closed evaluator with a dependency-free builtin rule engine.
- **Local validator** with a CLI: `a2a-testbed acs validate` (structural +
  semantic findings), plus `acs spec` (human-readable governance summary) and
  `acs init` (starter manifest scaffold). No `generate` — ACS manifests are
  authored intent, not a projection of a model.
- **Scenario integration**: `acs:` scenario field and `--acs` flag evaluate
  every step's wire exchange; verdicts surface in the CLI table, the JSON and
  Markdown reports, and the SVG badge.
- **Enforce mode** (`--acs-enforce` / `acs_enforce:` field): a deny/escalate
  blocks the handoff before dispatch and halts the flow.
- **Real evidence providers** (`acs.evidence`, e.g. `keyword_dlp`), auto-
  registered by the runner when a manifest references them.
- **OPA/Rego policy backend** (`acs.rego`) for `type: rego` manifests.
- **Playground**: a Validator-tab ACS mode (browser validator at parity with
  Python) and a Scenario-tab "Preview ACS" / "Enforce ACS" overlay that colors
  edges by verdict and evaluates the *real* response for live external agents.
- **ASSERT integration** (`examples/assert_integration`): an ASSERT
  `target.callable` that drives an A2A agent with ACS verdicts as judge
  evidence, OpenInference OTel spans (optional `[otel]` extra), and multi-turn
  `contextId` threading.

### Added — other

- **Java reference agent** (`agents/java-template`), completing the
  Python/Go/Node.js/Java polyglot subprocess story, with a gated polyglot test.
- **Browser↔Python parity guard** (`tests/test_browser_parity.py`) that fails
  on drift between the Python and TypeScript registries (contract ids + ACS
  finding-kinds / decisions / intervention points / ops).
- **CI** (`.github/workflows/ci.yml`): ruff + pytest on a Python 3.12/3.13
  matrix, and Biome + tsc + build for the playground.

### Changed

- **Playground tooling**: migrated to **pnpm**, replaced ESLint/Prettier with
  **Biome**, and added **Lefthook** git hooks.
- Mobile-friendly header/footer + touch-friendly canvas in the playground.
- SEO/discoverability: ACS-aware metadata, JSON-LD, and an `llms.txt` for
  AI-crawler discovery.

### Changed — A2A 1.0 (spec v1.0.1, a2a-sdk 1.2.2) with A2A 0.3 compatibility

The testbed advertised A2A 1.0 but spoke the pre-1.0 wire format (slash
method names, `kind` parts, bare Task results) almost everywhere — the
drift reported against the reference agent in
[a2aproject/A2A#1826](https://github.com/a2aproject/A2A/discussions/1826#discussioncomment-18226134).
Everything now speaks A2A 1.0 and stays backward compatible with 0.3.

- **Protocol dialects** (`transport/dialect.py`, mirrored by
  `playground/src/conformance/dialect.ts`): 1.0 and 0.3 method tables,
  request builders, `A2A-Version` handling, and 0.3 → 1.0 normalizers.
  Clients negotiate the version per agent from its AgentCard (1.0 unless
  the card is 0.3 or lists only 0.x JSONRPC interfaces).
- **Conformance suite** (CLI and browser): every contract probes in the
  agent's own version and checks 1.0-shaped results; 0.3 results are
  normalized first, 1.0 results never are. Rules introduced by 1.0 skip
  for 0.3 agents with an explicit detail. Contract ids are unchanged.
  `a2a-testbed conformance --protocol-version {1.0,0.3}` (and a selector
  in the playground) pins the version, e.g. to sweep the 0.3 surface of
  a dual-version agent.
- **4 new contracts** (62 transport contracts in total):
  `advertised_version_served` (catches the #1826 drift),
  `version_not_supported` (§3.6.2, `-32009`), `send_message_result_shape`
  (`{task}` / `{message}`, §9.4.1) and `streaming_jsonrpc_framing`
  (SSE frames are JSON-RPC responses, §9.4.2).
- **Contract fixes found while upgrading**: the SSE parser now accepts
  CRLF framing (the a2a-sdk's sse-starlette emits it — streams from any
  SDK-built agent previously parsed as empty); stream contracts unwrap
  JSON-RPC envelopes and accept message-only streams (§3.1.2);
  `tasks_cancel_sets_canceled` and the subscribe contracts act on a task
  that is still running (completed tasks are not cancelable /
  subscribable in 1.0) and accept `TaskNotCancelable`;
  `subscribe_replays_state` requires the Task as the first event for 1.0
  agents (§3.1.6);
  `agent_card_security_schemes` checks the 1.0 SecurityScheme oneof (the
  OpenAPI `type` form is 0.3's); card checks evaluate 0.3 cards in the 1.0
  layout via the a2a-sdk compat converter; push contracts accept 1.0
  StreamResponse webhooks.
- **Scenario runner**: sends `SendMessage` + `A2A-Version: 1.0` (or
  `message/send` to 0.3 agents); a 1.0 request answered with
  MethodNotFound is retried in 0.3 and the step detail says so (never
  under an injected fault, and drop / http_error steps still never
  contact the agent).
- **Testbed-hosted agents** (in-process agents, Python / Go / Node / Java
  templates) answer 1.0 and 0.3 callers in their own wire format; 1.0
  methods require `A2A-Version: 1.x` (absent = 0.3, §3.6.2). An agent
  declared with a 0.3 card behaves like a pre-1.0 deployment. In-process
  agents now return the spec's capability errors for streaming / push /
  extended card and TaskNotFound for task lookups instead of `-32601`.
- **Loader / card parsing** accept A2A 0.3 AgentCards (validated and
  converted with the a2a-sdk compat layer) and ignore unrecognized card
  fields, as the spec and the SDK's card resolver do — so the merged
  1.0 + 0.3 cards that a2a-sdk agents serving both versions publish load
  and sweep correctly. A card that claims 1.0 in the old top-level layout
  is treated as a (malformed) 1.0 card, not silently as 0.3. Cards that
  list a 0.3 interface are served with the 0.3 fields merged in, like the
  SDK does, so 0.3 clients can read them.
- **Reference task runner** (`examples/hosted-agents/cloudflare-task-runner`):
  implements every 1.0 method with 1.0 ProtoJSON payloads, 1.0 error codes
  with `google.rpc.ErrorInfo` details, strict `A2A-Version` negotiation,
  live `SubscribeToTask`, StreamResponse webhooks (also fired on cancel),
  and tasks that keep running if a streaming client disconnects; serves true 0.3
  payloads to 0.3 clients on the same URL (replacing the earlier hybrid),
  and advertises both versions in its card. `sdk_interop_check.py`
  drives it with both official a2a-sdk clients (1.0 and the SDK's 0.3
  compat client).
- **Math agent** (`examples/hosted-agents/cloudflare-math`): serves 1.0
  and 0.3, replies with a Message (it is stateless, so a Task would
  promise a GetTask it cannot honor), and returns the spec's capability
  errors for everything else.
- **Oracle agents** (`tests/oracles/sdk_agents.py`): a2a-sdk-built 1.0 and
  0.3 agents the suite is validated against; both pass every contract.
- New example: `examples/scenarios/mixed_versions.yaml` (a 1.0 and a 0.3
  agent talking both ways).
- `a2a-sdk[http-server]>=1.2.2`; spec pin moved to the v1.0.1 release
  (`3303592`).

**Upgrade notes.** Verdicts can change for agents whose card advertises
1.0 while they still serve 0.3 method names — they now fail
`advertised_version_served` instead of silently passing as 0.3. ACS
manifests that read an in-process agent's *response* see the 1.0
`{"message": {...}}` wrapper, and `input.method` / `tool_call.method`
is `SendMessage` rather than `message/send` (request-side paths such as
`message.parts.0.text` are unchanged).

### Added — conformance gate for CI

- **GitHub Action** (`action.yml`, `uses: ravikiran438/a2a-testbed@v0`):
  sweeps a live `url` and/or lints a `card` file, writes the job summary,
  uploads SARIF to code scanning and fails the check on violations.
  Self-tested in `.github/workflows/action-selftest.yml`. Usage in
  `docs/ci.md`; the stories it was built for in `docs/consumer.md`.
- **Report formats**: `--format table|json|junit|sarif|markdown` for stdout
  and repeatable `-o PATH` files (`.json`, `.xml` JUnit, `.sarif`, `.md`);
  a Markdown summary is appended to `$GITHUB_STEP_SUMMARY` when set.
- **Baseline** (`.a2a-conformance.yaml`, `--baseline`, `--write-baseline`):
  accepted failures, each with a required reason and optional owner and
  expiry. Accepted rows stay visible (suppressed in SARIF); stale and
  expired entries are reported. Under `--strict`, deviations can be
  accepted too.
- **SARIF for code scanning**: findings anchor to a repository file
  (`--sarif-location`), fingerprints use the contract and file rather than
  the agent URL (per-PR preview URLs do not reopen alerts), and
  `--sarif-category` / the `sarif-category` input separate agents checked
  by one workflow.
- **`a2a-testbed lint-card FILE`**: the 15 card-only contracts of the live
  sweep against an AgentCard file, no server needed.
- **`--only CONTRACT_ID`** to run part of the live sweep.
- **Release workflow** (`.github/workflows/release.yml`): builds, checks and
  smoke-tests the wheel, then publishes to PyPI with trusted publishing on
  a `v*` tag.

### Changed — conformance results for CI

- **Result status.** Every contract result now carries a status: `pass`,
  `warn` (passed with a deviation), `skip`, `fail`, or `error` (the agent
  did not answer). `passed` is unchanged. Contracts can return `Info(...)`
  for a passing detail that is not a deviation; the version-served,
  0.3 result-shape and message-only-stream notes now do, so `--strict` no
  longer fails a conformant agent on them, nor on skipped contracts.
- **Timeouts and retries.** Each contract has a time limit (`--timeout`,
  45s). Timeouts and connection errors are `error`, retried once
  (`--retries`); wrong answers are never retried. An SSE stream that
  opens and then goes silent without closing is the agent's answer, so
  it is a `fail`, not an `error`.
- **Missing methods stay deviations.** "does not implement … (-32601)"
  details (a method the agent advertises or A2A 1.0 requires) are `warn`,
  so `--strict` still fails them; they are not "does not apply" skips.
- **Exit codes.** `0` conformant, `1` a contract failed, `3` no failures but
  some checks went unanswered, `2` usage error or agent unreachable. A dead
  URL is caught up front (exit 2) instead of producing 62 failures.
- **Push receiver.** `--push-receiver auto|local|hosted|off|URL`: loopback
  agents get an in-process receiver on 127.0.0.1 (no external service);
  remote agents use the hosted one. An unreachable or disabled receiver
  skips push delivery instead of failing it.
- **Installable from PyPI.** The A2A spec pin ships inside the package
  (`spec_pin.toml`), so a wheel reports the right spec instead of
  `unknown` or another project's `pyproject.toml`. README links are
  absolute so they work on PyPI, and the package ships `py.typed`.
- Two inconclusive outcomes are now reported as skips (`tasks_list_sorted_desc`
  with fewer than two tasks, `streaming_artifact_update_shape` with no
  artifact updates), in Python and the playground.

### Changed — AG-UI 1.0 for the ACS verdict projection

- **Valid AG-UI 1.0 events.** An escalation's `RUN_FINISHED` interrupt now
  carries the required `threadId` and `runId` (`project_verdict(...,
  thread_id=, run_id=)` / `projectVerdict(v, { threadId, runId })`, with
  placeholder defaults for standalone use).
- **Unique interrupt ids.** Each escalation gets its own id
  (`acs-escalate-<point>-<random>`), so two escalations at the same
  intervention point in one thread can no longer answer each other's resume.
- **Resume arrays.** `resolve_escalation` / `resolveEscalation` accept the
  AG-UI 1.0 `RunAgentInput.resume` array and pick the entry whose
  `interruptId` matches. No matching entry, or a single entry addressed to a
  different interrupt, fails closed to `deny`; a single entry without an
  `interruptId` is still accepted.
- **Checked against the official SDK.** `ag-ui-protocol` (1.x) joins the
  `test`/`dev` extras, and every projected event and resume entry is
  validated against its models; Python and playground output are identical.

## [0.1.0a1]

- Initial alpha: multi-agent A2A scenario runner, polyglot runtimes
  (Python/Go/Node.js), fault injection, virtual time, observer pattern,
  58 A2A 1.0 conformance contracts, extension-manifest validation, and the
  in-browser playground.
