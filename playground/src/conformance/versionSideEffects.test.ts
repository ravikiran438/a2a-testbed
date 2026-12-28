// transport.version_not_supported in the browser: a rejected request
// leaves no trace. Mirrors tests/integration/test_version_side_effects.py
// with fake agents behind a stubbed fetch.

import { afterEach, expect, it, vi } from 'vitest';
import { clearAllSweepCaches } from './cache';
import { versionNotSupported } from './contracts/version';

const AGENT = 'https://agent.example.test';

function fakeAgent(opts: { leaky: boolean; hasList?: boolean; code?: number }) {
  const tasks: Record<string, unknown>[] = [];
  const json = (body: unknown) =>
    new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } });
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith('/.well-known/agent-card.json')) {
      return json({
        name: 'Version probe target',
        description: 'Fake agent for the side-effect check.',
        version: '1.0.0',
        supportedInterfaces: [
          { url: `${AGENT}/rpc`, protocolBinding: 'JSONRPC', protocolVersion: '1.0' },
        ],
        capabilities: {},
        defaultInputModes: ['text/plain'],
        defaultOutputModes: ['text/plain'],
        skills: [{ id: 's', name: 's', description: 's', tags: ['s'] }],
      });
    }
    const body = JSON.parse(String(init?.body ?? '{}'));
    const version = new Headers(init?.headers).get('a2a-version');
    if (body.method === 'SendMessage' && version === '99.0') {
      if (opts.leaky) {
        tasks.push({
          id: 'task-1',
          contextId: body.params.message.contextId,
          status: { state: 'TASK_STATE_COMPLETED', timestamp: '2026-12-27T00:00:00Z' },
        });
      }
      return json({
        jsonrpc: '2.0',
        id: body.id,
        error: { code: opts.code ?? -32009, message: 'no' },
      });
    }
    if (body.method === 'ListTasks' && opts.hasList !== false) {
      return json({ jsonrpc: '2.0', id: body.id, result: { tasks } }); // ignores the filter
    }
    return json({ jsonrpc: '2.0', id: body.id, error: { code: -32601, message: 'not found' } });
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  clearAllSweepCaches();
});

it('passes a clean rejection', async () => {
  vi.stubGlobal('fetch', fakeAgent({ leaky: false }));
  expect(await versionNotSupported.verify(AGENT)).toBeUndefined();
});

it('flags a task created before rejecting', async () => {
  vi.stubGlobal('fetch', fakeAgent({ leaky: true }));
  expect(await versionNotSupported.verify(AGENT)).toContain('had already created task');
});

it('passes when side effects cannot be observed', async () => {
  vi.stubGlobal('fetch', fakeAgent({ leaky: true, hasList: false }));
  expect(await versionNotSupported.verify(AGENT)).toBeUndefined();
});

it('reports a wrong code and a side effect together', async () => {
  vi.stubGlobal('fetch', fakeAgent({ leaky: true, code: -32600 }));
  const detail = await versionNotSupported.verify(AGENT);
  expect(detail).toContain('spec mandates -32009');
  expect(detail).toContain('had already created task');
});
