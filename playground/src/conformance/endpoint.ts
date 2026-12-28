// Where a sweep sends its JSON-RPC calls. Mirrors the Python
// `a2a_testbed.transport.endpoint`: the AgentCard names its endpoint in
// `supportedInterfaces[].url` for the JSONRPC binding (§8.3.1; a 0.3
// card's top-level `url` is converted to the same shape). When the card
// names another origin than the one being swept (a preview whose card
// still points at production), the card's path is used on the swept
// origin. A card without a JSONRPC interface falls back to `/a2a/v1/`.

import { cardToV10, type Dialect, detectDialect } from './dialect';

export const DEFAULT_RPC_PATH = '/a2a/v1/';

export type EndpointSource = 'card' | 'card-path' | 'default';

export interface RpcEndpoint {
  url: string;
  source: EndpointSource;
  /** The URL the card advertises, when it advertises one. */
  advertised?: string;
}

function httpUrl(value: unknown): URL | null {
  if (typeof value !== 'string' || !value) return null;
  try {
    const u = new URL(value);
    return (u.protocol === 'http:' || u.protocol === 'https:') && u.host ? u : null;
  } catch {
    return null;
  }
}

function sameVersion(advertised: unknown, dialect: Dialect): boolean {
  return (
    String(advertised ?? '')
      .split('.')
      .slice(0, 2)
      .join('.') === dialect
  );
}

/** The JSON-RPC URL the card advertises for `dialect`, if any. */
export function cardRpcUrl(card: unknown, dialect: Dialect = detectDialect(card)): string | null {
  if (!card || typeof card !== 'object') return null;
  const interfaces = cardToV10(card).supportedInterfaces;
  if (!Array.isArray(interfaces)) return null;
  const jsonrpc = interfaces.filter(
    (i): i is Record<string, unknown> =>
      Boolean(i) &&
      typeof i === 'object' &&
      String((i as Record<string, unknown>).protocolBinding ?? '').toUpperCase() === 'JSONRPC' &&
      httpUrl((i as Record<string, unknown>).url) !== null,
  );
  const match = jsonrpc.find((i) => sameVersion(i.protocolVersion, dialect)) ?? jsonrpc[0];
  return match ? String(match.url) : null;
}

/** Pick the JSON-RPC URL for a sweep of `agentUrl`. */
export function resolveRpcEndpoint(
  agentUrl: string,
  card: unknown,
  dialect?: Dialect,
): RpcEndpoint {
  const advertised = cardRpcUrl(card, dialect);
  if (advertised === null) {
    return { url: agentUrl.replace(/\/$/, '') + DEFAULT_RPC_PATH, source: 'default' };
  }
  const swept = new URL(agentUrl);
  const target = new URL(advertised);
  if (
    swept.protocol === target.protocol &&
    swept.host.toLowerCase() === target.host.toLowerCase()
  ) {
    return { url: advertised, source: 'card', advertised };
  }
  return {
    url: `${swept.origin}${target.pathname || '/'}${target.search}`,
    source: 'card-path',
    advertised,
  };
}
