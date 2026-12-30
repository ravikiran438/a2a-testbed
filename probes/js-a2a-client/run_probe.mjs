// Copyright 2026 Ravi Kiran Kadaboina
// Licensed under the Apache License, Version 2.0.
//
// Run the SDK-neutral client cases (../client-cases.json) against the
// @a2a-js/sdk client, the JavaScript twin of ../python-a2a-client.
//
// Each case's AgentCard goes to ClientFactory.createFromAgentCard; when a
// client is created, it sends one message through a recording fetch that
// answers like an agent would. Nothing leaves the process. The result says
// which binding, URL and tenant the client used, and whether that follows
// A2A 1.0 §8.3.2.
//
//   node run_probe.mjs [--json OUT.json] [--markdown OUT.md]
//
// Exit code: 0 when every case with a spec verdict matched, 1 otherwise.

import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Role } from '@a2a-js/sdk';
import {
  ClientFactory,
  ClientFactoryOptions,
  JsonRpcTransportFactory,
  RestTransportFactory,
} from '@a2a-js/sdk/client';

const here = dirname(fileURLToPath(import.meta.url));
const CASES = JSON.parse(readFileSync(join(here, '..', 'client-cases.json'), 'utf-8')).cases;
const SDK = '@a2a-js/sdk (JavaScript)';
// The package does not export its package.json; read it from node_modules.
const VERSION = JSON.parse(
  readFileSync(join(here, 'node_modules', '@a2a-js', 'sdk', 'package.json'), 'utf-8'),
).version;

const REPLY = { messageId: 'reply', role: 'ROLE_AGENT', parts: [{ text: 'ok' }] };

function card(c) {
  return {
    name: `client case ${c.id}`,
    description: c.title,
    version: '1.0.0',
    supportedInterfaces: c.interfaces.map((i) => ({
      url: i.url,
      protocolBinding: i.binding,
      protocolVersion: i.version ?? '',
      tenant: i.tenant ?? '',
    })),
    capabilities: { streaming: false },
    defaultInputModes: ['text/plain'],
    defaultOutputModes: ['text/plain'],
    skills: [{ id: 'echo', name: 'Echo', description: 'Echo.', tags: ['echo'] }],
  };
}

function recorder() {
  const requests = [];
  const fetchImpl = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    const body = init.body ? String(init.body) : '';
    const headers = new Headers(init.headers ?? {});
    requests.push({ url, body, headers });
    let parsed = {};
    try {
      parsed = body ? JSON.parse(body) : {};
    } catch {
      parsed = {};
    }
    const reply =
      parsed.jsonrpc === '2.0'
        ? { jsonrpc: '2.0', id: parsed.id ?? null, result: { message: REPLY } }
        : { message: REPLY };
    return new Response(JSON.stringify(reply), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  };
  return { requests, fetchImpl };
}

function observed(request, interfaces) {
  let body = {};
  try {
    body = request.body ? JSON.parse(request.body) : {};
  } catch {
    body = {};
  }
  const url = request.url;
  if (body.jsonrpc === '2.0') {
    return {
      outcome: 'created',
      binding: 'JSONRPC',
      url: url.replace(/\/$/, ''),
      tenant: body.params?.tenant || null,
      a2aVersion: request.headers.get('A2A-Version'),
    };
  }
  let tenant = body.tenant || null;
  let base = url.includes('/message:') ? url.slice(0, url.indexOf('/message:')) : url;
  const path = new URL(url).pathname;
  for (const entry of interfaces) {
    const prefix = new URL(entry.url).pathname.replace(/\/$/, '');
    if (!path.startsWith(prefix)) continue;
    const parts = path.slice(prefix.length).split('/').filter(Boolean);
    if (parts.length === 2 && parts[1].startsWith('message:') && (!tenant || tenant === parts[0])) {
      tenant = parts[0];
      base = url.slice(0, url.indexOf(`/${parts[0]}/message:`));
    }
  }
  return {
    outcome: 'created',
    binding: 'HTTP+JSON',
    url: base.replace(/\/$/, ''),
    tenant,
    a2aVersion: request.headers.get('A2A-Version'),
  };
}

const FACTORIES = {
  JSONRPC: (fetchImpl) => new JsonRpcTransportFactory({ fetchImpl }),
  'HTTP+JSON': (fetchImpl) => new RestTransportFactory({ fetchImpl }),
};

async function runCase(c) {
  const { requests, fetchImpl } = recorder();
  const bindings = c.clientBindings ?? ['JSONRPC'];
  const transports = bindings.filter((b) => FACTORIES[b]).map((b) => FACTORIES[b](fetchImpl));
  const options = ClientFactoryOptions.createFrom(ClientFactoryOptions.default, { transports });
  // The default options bring their own transports; keep only the ones the
  // case configures, so clientBindings means what it says.
  options.transports = transports;
  let client;
  try {
    client = await new ClientFactory(options).createFromAgentCard(card(c));
  } catch (err) {
    return { outcome: 'refused', error: `${err?.name ?? 'Error'}: ${err?.message ?? err}` };
  }
  try {
    await client.sendMessage({
      message: {
        messageId: crypto.randomUUID(),
        role: Role.ROLE_USER,
        parts: [{ content: { $case: 'text', value: 'client probe' } }],
      },
    });
  } catch (err) {
    if (!requests.length) {
      return { outcome: 'error', error: `${err?.name ?? 'Error'}: ${err?.message ?? err}` };
    }
  }
  if (!requests.length) return { outcome: 'error', error: 'the client sent no request' };
  return observed(requests[0], c.interfaces);
}

function verdict(c, got) {
  if (c.observe) return ['observed', []];
  const diffs = [];
  for (const [key, want] of Object.entries(c.expect)) {
    let have = got[key] ?? null;
    let expected = want;
    if (key === 'url' && typeof have === 'string') {
      have = have.replace(/\/$/, '');
      expected = want.replace(/\/$/, '');
    }
    if (have !== expected) diffs.push(`${key}: expected ${JSON.stringify(want)}, got ${JSON.stringify(have)}`);
  }
  return [diffs.length ? 'differs' : 'match', diffs];
}

function describe(o) {
  if (o.outcome !== 'created') return `${o.outcome} (${o.error ?? ''})`;
  return `${o.binding} ${o.url}${o.tenant ? `, tenant ${o.tenant}` : ''}`;
}

function markdown(results) {
  const judged = results.filter((r) => r.verdict !== 'observed').length;
  const matched = results.filter((r) => r.verdict === 'match').length;
  const marks = { match: '✅', differs: '❌', observed: 'ℹ️' };
  const lines = [
    `### ${SDK} ${VERSION}: ${matched}/${judged} cases follow §8.3.2`,
    '',
    '| Case | Rule | Title | Client did | Verdict |',
    '|---|---|---|---|---|',
    ...results.map(
      (r) =>
        `| ${r.id} | ${r.rule} | ${r.title} | ${describe(r.observed).replaceAll('|', '\\|')} | ${marks[r.verdict]} ${r.differences.join('; ')} |`,
    ),
  ];
  return `${lines.join('\n')}\n`;
}

const args = process.argv.slice(2);
const option = (name) => {
  const i = args.indexOf(name);
  return i >= 0 ? args[i + 1] : undefined;
};

const results = [];
for (const c of CASES) {
  const got = await runCase(c);
  const [state, differences] = verdict(c, got);
  results.push({ id: c.id, rule: c.rule, title: c.title, observed: got, verdict: state, differences });
}
const text = markdown(results);
if (option('--json')) {
  writeFileSync(option('--json'), `${JSON.stringify({ sdk: SDK, version: VERSION, results }, null, 2)}\n`);
}
if (option('--markdown')) writeFileSync(option('--markdown'), text);
process.stdout.write(text);
process.exit(results.some((r) => r.verdict === 'differs') ? 1 : 0);
