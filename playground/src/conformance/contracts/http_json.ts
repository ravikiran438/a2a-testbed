// HTTP+JSON (A2A 1.0 §11) and gRPC (§10) binding contracts, twins of the
// CLI's transport.rest_error_info, transport.rest_content_type and
// transport.grpc_error_info.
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

export const grpcErrorInfo: Contract = {
  id: 'transport.grpc_error_info',
  specSection: '§10.6',
  description: 'gRPC errors carry an A2A google.rpc.ErrorInfo detail and the §5.4 status code.',
  category: 'transport',
  async verify() {
    return 'skipped — browsers cannot speak gRPC; run the CLI with --binding grpc for §10';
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
