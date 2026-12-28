// AgentCard signature verification (A2A 1.0 §8.4), the browser twin of
// src/a2a_testbed/contracts/transport/card_signature.py. Both walk the
// same generated field rules (card_canonical_schema.json) and try the
// same four canonical forms in the same order:
//
//   spec   §8.4.1 exactly: proto field presence decides, REQUIRED kept,
//          fields the proto does not define kept as received.
//   proto  as spec, without the fields the A2A 1.0 proto does not define
//          (the a2a-sdk's dual-version server adds the 0.3 top-level
//          url, preferredTransport and protocolVersion after signing).
//   sdk    the a2a-sdk signer's form: unknown fields dropped, then empty
//          REQUIRED fields and every empty string, list and object.
//   raw    the card as served, minus `signatures`.

import schemaText from '../../../src/a2a_testbed/contracts/transport/card_canonical_schema.json?raw';

interface FieldRule {
  kind: 'string' | 'bool' | 'integer' | 'number' | 'enum' | 'message' | 'opaque';
  required: boolean;
  presence: boolean;
  repeated: boolean;
  map: boolean;
  message?: string;
  enumDefault?: string;
}

interface Schema {
  root: string;
  messages: Record<string, { fields: Record<string, FieldRule> }>;
}

const SCHEMA: Schema = JSON.parse(schemaText);

export const SUPPORTED_ALGS = [
  'ES256',
  'ES384',
  'ES512',
  'RS256',
  'RS384',
  'RS512',
  'PS256',
  'PS384',
  'PS512',
  'EdDSA',
] as const;

export const FORMS = ['spec', 'proto', 'sdk', 'raw'] as const;
export type CanonicalForm = (typeof FORMS)[number];

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type JsonObject = { [key: string]: Json };

function isObject(value: unknown): value is JsonObject {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isDefault(value: Json, rule: FieldRule): boolean {
  if (rule.repeated || rule.map) {
    return (
      (Array.isArray(value) && value.length === 0) ||
      (isObject(value) && Object.keys(value).length === 0)
    );
  }
  switch (rule.kind) {
    case 'string':
      return value === '';
    case 'bool':
      return value === false;
    case 'integer':
    case 'number':
      return value === 0 || value === '0';
    case 'enum':
      return value === rule.enumDefault || value === 0;
    default:
      return false;
  }
}

function walkValue(
  value: Json,
  rule: FieldRule,
  keepRequired: boolean,
  unknown: string[] | null,
  path: string,
): Json {
  const one = (item: Json, where: string): Json =>
    rule.kind === 'message' && rule.message && isObject(item)
      ? walkMessage(item, rule.message, keepRequired, unknown, where)
      : item;
  if (rule.map && isObject(value)) {
    const out: JsonObject = {};
    for (const [k, v] of Object.entries(value)) if (v !== null) out[k] = one(v, `${path}.${k}`);
    return out;
  }
  if (rule.repeated && Array.isArray(value)) return value.map((v, i) => one(v, `${path}[${i}]`));
  return one(value, path);
}

/** Apply the §8.4.1 rules to one message. With `unknown` given, fields
 * the proto does not define are dropped and their paths collected;
 * otherwise they are kept as received. */
function walkMessage(
  obj: JsonObject,
  name: string,
  keepRequired: boolean,
  unknown: string[] | null = null,
  path = '',
): JsonObject {
  const fields = SCHEMA.messages[name]?.fields ?? {};
  const out: JsonObject = {};
  for (const [key, value] of Object.entries(obj)) {
    if (value === null || value === undefined) continue;
    const where = path ? `${path}.${key}` : key;
    const rule = fields[key];
    if (!rule) {
      if (unknown) unknown.push(where);
      else out[key] = value; // not in the proto: keep exactly as received
      continue;
    }
    const processed = walkValue(value, rule, keepRequired, unknown, where);
    if (keepRequired && rule.required) out[key] = processed;
    else if (rule.presence && !(rule.repeated || rule.map)) out[key] = processed;
    else if (!isDefault(processed, rule)) out[key] = processed;
  }
  return out;
}

function cleanEmpty(value: Json): Json | undefined {
  if (Array.isArray(value)) {
    const out = value.map(cleanEmpty).filter((v): v is Json => v !== undefined);
    return out.length ? out : undefined;
  }
  if (isObject(value)) {
    const out: JsonObject = {};
    for (const [k, v] of Object.entries(value)) {
      const c = cleanEmpty(v);
      if (c !== undefined) out[k] = c;
    }
    return Object.keys(out).length ? out : undefined;
  }
  if (value === '' || value === null) return undefined;
  return value;
}

export function canonicalPayload(card: JsonObject, form: CanonicalForm): JsonObject {
  const body: JsonObject = {};
  for (const [k, v] of Object.entries(card)) if (k !== 'signatures') body[k] = v;
  if (form === 'raw') return body;
  if (form === 'spec') return walkMessage(body, SCHEMA.root, true);
  if (form === 'proto') return walkMessage(body, SCHEMA.root, true, []);
  return (cleanEmpty(walkMessage(body, SCHEMA.root, false, [])) as JsonObject | undefined) ?? {};
}

/** Paths of the card's fields the A2A 1.0 proto does not define. */
export function fieldsOutsideProto(card: JsonObject): string[] {
  const unknown: string[] = [];
  const body: JsonObject = {};
  for (const [k, v] of Object.entries(card)) if (k !== 'signatures') body[k] = v;
  walkMessage(body, SCHEMA.root, true, unknown);
  return unknown;
}

/** RFC 8785: JSON.stringify already writes ECMAScript numbers and
 * strings; JCS adds key order by UTF-16 code units (the default sort). */
export function jcs(value: Json): string {
  if (Array.isArray(value)) return `[${value.map(jcs).join(',')}]`;
  if (isObject(value)) {
    const keys = Object.keys(value).sort();
    return `{${keys.map((k) => `${JSON.stringify(k)}:${jcs(value[k])}`).join(',')}}`;
  }
  if (typeof value === 'number' && !Number.isFinite(value)) {
    throw new Error('JCS has no form for NaN or Infinity');
  }
  return JSON.stringify(value);
}

export function b64urlDecode(text: string): Uint8Array<ArrayBuffer> {
  const b64 = text.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (text.length % 4)) % 4);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function b64urlEncode(bytes: Uint8Array): string {
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

// --------------------------------------------------------------------------
// Keys
// --------------------------------------------------------------------------

export class KeyUnavailable extends Error {}

type Jwk = JsonWebKey & { kid?: string };

// Trusted keys for card signatures, the browser's --card-jwks. A JWKS
// object, or null to rely on each signature's jku alone.
let trustedJwks: { keys?: Jwk[] } | null = null;

export function setTrustedCardJwks(jwks: { keys?: Jwk[] } | null): void {
  trustedJwks = jwks;
}

function findKey(jwks: unknown, kid: string): Jwk | undefined {
  const keys = isObject(jwks) ? (jwks as { keys?: unknown }).keys : undefined;
  if (!Array.isArray(keys)) return undefined;
  return keys.find((k) => isObject(k) && (k as { kid?: unknown }).kid === kid) as Jwk | undefined;
}

export class KeyStore {
  private cache = new Map<string, unknown>();

  private async jwks(url: string): Promise<unknown> {
    if (!this.cache.has(url)) {
      let resp: Response;
      try {
        resp = await fetch(url);
      } catch (err) {
        // In a browser this is usually CORS: the key host does not allow
        // this page to read it. The CLI has no such limit.
        throw new KeyUnavailable(`could not read keys from ${url}: ${(err as Error).message}`);
      }
      if (resp.status !== 200) throw new KeyUnavailable(`${url} answered HTTP ${resp.status}`);
      try {
        this.cache.set(url, await resp.json());
      } catch {
        throw new KeyUnavailable(`${url} did not return JSON`);
      }
    }
    return this.cache.get(url);
  }

  async keyFor(kid: string, jku: string | undefined): Promise<[Jwk, string]> {
    if (trustedJwks) {
      const key = findKey(trustedJwks, kid);
      if (key) return [key, 'trusted key store'];
    }
    if (jku) {
      const key = findKey(await this.jwks(jku), kid);
      if (key) return [key, `jku ${jku}`];
      throw new KeyUnavailable(`no key with kid ${JSON.stringify(kid)} at ${jku}`);
    }
    if (trustedJwks)
      throw new KeyUnavailable(`no key with kid ${JSON.stringify(kid)} in the trusted key store`);
    throw new KeyUnavailable(
      'the signature names no jku and no trusted key was given (--card-jwks)',
    );
  }
}

// --------------------------------------------------------------------------
// WebCrypto verification
// --------------------------------------------------------------------------

function importParams(
  alg: string,
  jwk: Jwk,
): {
  key: AlgorithmIdentifier | EcKeyImportParams | RsaHashedImportParams;
  verify: AlgorithmIdentifier | EcdsaParams | RsaPssParams;
} {
  const bits = alg.slice(2);
  const hash = `SHA-${bits}`;
  if (alg.startsWith('ES')) {
    const namedCurve = { '256': 'P-256', '384': 'P-384', '512': 'P-521' }[bits] ?? 'P-256';
    return { key: { name: 'ECDSA', namedCurve }, verify: { name: 'ECDSA', hash } };
  }
  if (alg.startsWith('RS')) {
    return { key: { name: 'RSASSA-PKCS1-v1_5', hash }, verify: { name: 'RSASSA-PKCS1-v1_5' } };
  }
  if (alg.startsWith('PS')) {
    return {
      key: { name: 'RSA-PSS', hash },
      verify: { name: 'RSA-PSS', saltLength: Number(bits) / 8 },
    };
  }
  // EdDSA: RFC 8037 OKP keys; Ed25519 is the curve browsers implement.
  return { key: { name: jwk.crv ?? 'Ed25519' }, verify: { name: jwk.crv ?? 'Ed25519' } };
}

export async function verifyJws(
  protectedB64: string,
  payload: Uint8Array,
  signature: string,
  jwk: Jwk,
  alg: string,
): Promise<boolean> {
  try {
    const params = importParams(alg, jwk);
    const { kid: _kid, alg: _alg, use: _use, key_ops: _ops, ...material } = jwk;
    const key = await crypto.subtle.importKey('jwk', material, params.key, false, ['verify']);
    const input = new TextEncoder().encode(`${protectedB64}.${b64urlEncode(payload)}`);
    return await crypto.subtle.verify(params.verify, key, b64urlDecode(signature), input);
  } catch {
    return false;
  }
}

// --------------------------------------------------------------------------
// The check (same verdicts as check_card_signatures in Python)
// --------------------------------------------------------------------------

const FORM_LABEL: Record<'sdk' | 'raw', string> = {
  sdk: "the a2a-sdk signer's form, which also drops empty REQUIRED fields",
  raw: 'the card as served, without §8.4.1 default removal',
};

function formNote(i: number, form: Exclude<CanonicalForm, 'spec'>, card: JsonObject): string {
  if (form === 'proto') {
    return (
      `signatures[${i}] verifies only without the fields outside the A2A 1.0 AgentCard ` +
      `(${fieldsOutsideProto(card).join(', ')}): they were added after signing, so the signature ` +
      'does not cover them and a verifier following §8.4.1 rejects the card'
    );
  }
  return `signatures[${i}] verifies only over ${FORM_LABEL[form]}; a verifier following §8.4.1 rejects it`;
}

function protectedHeader(entry: unknown): JsonObject | null {
  if (!isObject(entry) || typeof entry.protected !== 'string') return null;
  try {
    const header = JSON.parse(
      new TextDecoder('utf-8', { fatal: true }).decode(b64urlDecode(entry.protected)),
    );
    return isObject(header) ? header : null;
  } catch {
    return null;
  }
}

/** Returns undefined (pass) or a detail; throws an Error to fail. */
export async function checkCardSignatures(
  card: JsonObject,
  keys = new KeyStore(),
): Promise<string | undefined> {
  const signatures = card.signatures;
  if (!Array.isArray(signatures) || signatures.length === 0) {
    return 'skipped — the AgentCard is unsigned (signatures are OPTIONAL, §8.4)';
  }
  const encoder = new TextEncoder();
  const payloads = Object.fromEntries(
    FORMS.map((form) => [form, encoder.encode(jcs(canonicalPayload(card, form)))]),
  ) as Record<CanonicalForm, Uint8Array>;

  const problems: string[] = [];
  const unavailable: string[] = [];
  const verified: string[][] = [];
  for (const [i, entry] of signatures.entries()) {
    const header = protectedHeader(entry);
    if (!header) {
      problems.push(`signatures[${i}].protected is not a base64url JSON object`);
      continue;
    }
    const { alg, kid, jku, typ } = header;
    if (typeof alg !== 'string' || !alg) {
      problems.push(`signatures[${i}] protected header has no alg (MUST, §8.4.2)`);
      continue;
    }
    if (typeof kid !== 'string' || !kid) {
      problems.push(`signatures[${i}] protected header has no kid (MUST, §8.4.2)`);
      continue;
    }
    if (!(SUPPORTED_ALGS as readonly string[]).includes(alg)) {
      problems.push(
        `signatures[${i}] uses alg ${alg}, which a public AgentCard can't be verified with (use an asymmetric algorithm such as ES256)`,
      );
      continue;
    }
    let jwk: Jwk;
    let source: string;
    try {
      [jwk, source] = await keys.keyFor(kid, typeof jku === 'string' ? jku : undefined);
    } catch (err) {
      if (!(err instanceof KeyUnavailable)) throw err;
      unavailable.push(`signatures[${i}]: ${err.message}`);
      continue;
    }
    const sig = String((entry as JsonObject).signature ?? '');
    let form: CanonicalForm | undefined;
    for (const f of FORMS) {
      if (await verifyJws((entry as JsonObject).protected as string, payloads[f], sig, jwk, alg)) {
        form = f;
        break;
      }
    }
    if (!form) {
      problems.push(
        `signatures[${i}] (kid ${kid}, key from ${source}) does not verify over the card`,
      );
      continue;
    }
    const notes: string[] = [];
    if (form !== 'spec') notes.push(formNote(i, form, card));
    if (typ !== 'JOSE')
      notes.push(`signatures[${i}] typ is ${pyRepr(typ)}, SHOULD be "JOSE" (§8.4.2)`);
    if (source.startsWith('jku http://')) {
      notes.push(`signatures[${i}] key fetched over plain http; SHOULD be HTTPS (§8.4.3)`);
    }
    verified.push(notes);
  }

  if (verified.some((notes) => notes.length === 0)) return undefined;
  if (verified.length) return verified.flat().join('; ');
  if (problems.length) throw new Error([...problems, ...unavailable].join('; '));
  return `skipped — no key to verify with: ${unavailable.join('; ')}`;
}

// The CLI prints the header value with Python's repr; match it so the
// two report the same text.
function pyRepr(value: unknown): string {
  if (value === undefined || value === null) return 'None';
  return typeof value === 'string' ? `'${value}'` : String(value);
}
