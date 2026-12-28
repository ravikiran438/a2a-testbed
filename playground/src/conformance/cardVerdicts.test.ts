// The browser validator's card contracts give the verdicts recorded in
// tests/fixtures/card_verdicts.json, the same file the CLI is tested
// against (tests/integration/test_card_verdicts.py). A rule changed on
// one side only fails one of the two tests, so they cannot drift apart.

import { readFileSync } from 'node:fs';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { clearAllSweepCaches } from './cache';
import { setTrustedCardJwks } from './cardSignature';
import { ALL_CONTRACTS } from './contracts';

interface VerdictCase {
  id: string;
  title: string;
  card: unknown;
  expect: Record<string, 'pass' | 'warn' | 'skip' | 'fail'>;
}

const FIXTURE = new URL('../../../tests/fixtures/card_verdicts.json', import.meta.url);
const DATA = JSON.parse(readFileSync(FIXTURE, 'utf-8'));
const CASES: VerdictCase[] = DATA.cases;

// Public keys for the signed cases (tests/fixtures/make_signed_card_cases.py),
// the browser's --card-jwks.
beforeAll(() => setTrustedCardJwks(DATA.trustedJwks));
afterAll(() => setTrustedCardJwks(null));

// The CLI lints a card file by serving it from a loopback address.
const AGENT_URL = 'http://127.0.0.1:9';

// "skipped — agent does not implement X (-32601)" is a gap in the agent,
// scored as a deviation, as in the Python `is_skip_detail`.
const MISSING_METHOD = /does not implement .*\(-32601\)/;

function outcome(detail: string | undefined): 'pass' | 'warn' | 'skip' {
  if (!detail) return 'pass';
  const text = detail.trimStart();
  return text.toLowerCase().startsWith('skipped') && !MISSING_METHOD.test(text) ? 'skip' : 'warn';
}

afterEach(() => {
  vi.unstubAllGlobals();
  clearAllSweepCaches();
});

describe('card verdicts match the shared file', () => {
  it.each(CASES.map((c) => [c.id, c] as const))('%s', async (_id, testCase) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(JSON.stringify(testCase.card), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          }),
      ),
    );
    const actual: Record<string, string> = {};
    for (const id of Object.keys(testCase.expect)) {
      const contract = ALL_CONTRACTS.find((c) => c.id === id);
      if (!contract) throw new Error(`${id} is not in the browser registry`);
      try {
        actual[id] = outcome(await contract.verify(AGENT_URL));
      } catch {
        actual[id] = 'fail';
      }
    }
    expect(actual).toEqual(testCase.expect);
  });
});
