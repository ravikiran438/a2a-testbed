// HTTP+JSON binding contracts (A2A 1.0 §11), twins of the CLI's
// transport.rest_error_info and transport.rest_content_type.
//
// The browser validator sweeps the JSON-RPC binding; HTTP+JSON sweeps
// run in the CLI and the GitHub Action (`--binding`). These entries keep
// the browser's registry in step with the CLI's and say so in the result.

import type { Contract } from '../types';

const BROWSER_SKIP =
  'skipped — the browser validator sweeps the JSON-RPC binding; run the CLI with --binding http-json for §11';

export const restErrorInfo: Contract = {
  id: 'transport.rest_error_info',
  specSection: '§11.6',
  description:
    'HTTP+JSON errors are google.rpc.Status with an A2A ErrorInfo detail and the §5.4 HTTP status.',
  category: 'transport',
  async verify() {
    return BROWSER_SKIP;
  },
};

export const restContentType: Contract = {
  id: 'transport.rest_content_type',
  specSection: '§11.1',
  description: 'HTTP+JSON responses use the application/a2a+json media type.',
  category: 'transport',
  async verify() {
    return BROWSER_SKIP;
  },
};
