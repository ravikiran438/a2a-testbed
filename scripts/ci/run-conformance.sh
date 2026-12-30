#!/usr/bin/env bash
# Driver for the a2a-testbed GitHub Action (action.yml). Reads INPUT_*
# environment variables, runs `lint-card` and/or `conformance`, writes
# reports to $RUNNER_TEMP/a2a-conformance and sets step outputs. It
# never fails the step itself; action.yml's last step enforces the
# combined exit code so the SARIF upload always runs first.
set -uo pipefail

url="${INPUT_URL:-}"
card="${INPUT_CARD:-}"
out="${GITHUB_OUTPUT:-/dev/null}"

mcp_url="${INPUT_MCP_URL:-}"
if [ -z "$url" ] && [ -z "$card" ] && [ -z "$mcp_url" ]; then
  echo "::error::a2a-testbed action: set 'url' (live sweep), 'card' (AgentCard lint), 'mcp-url', or several"
  echo "exit-code=2" >> "$out"
  exit 0
fi

if [ -n "${INPUT_PACKAGE:-}" ]; then
  tool=(uvx --quiet --with grpcio --from "$INPUT_PACKAGE" a2a-testbed)
else
  # Build from the action's own checkout, so the tool always matches the
  # action ref. [tool.uv] cache-keys in pyproject.toml make uv rebuild it
  # whenever the sources change.
  # grpcio lets the sweep speak gRPC to an agent whose card offers only
  # that binding (or with binding: grpc).
  tool=(uvx --quiet --with grpcio --from "${ACTION_PATH:?ACTION_PATH not set}" a2a-testbed)
fi

# One directory per invocation, so two uses of the action in a job do not
# overwrite each other's reports.
mkdir -p "${RUNNER_TEMP:-/tmp}"
report_dir="$(mktemp -d "${RUNNER_TEMP:-/tmp}/a2a-conformance.XXXXXX")" || {
  echo "::error::cannot create a report directory under ${RUNNER_TEMP:-/tmp}"
  echo "exit-code=2" >> "$out"
  exit 0
}
echo "report-dir=$report_dir" >> "$out"

common=()
baseline="${INPUT_BASELINE:-.a2a-conformance.yaml}"
if [ "$baseline" = "none" ]; then
  common+=(--baseline none)
elif [ -f "$baseline" ] || [ "$baseline" != ".a2a-conformance.yaml" ]; then
  # A non-default path that does not exist is passed through so the CLI
  # reports it (exit 2) instead of silently running without it.
  common+=(--baseline "$baseline")
fi
[ "${INPUT_STRICT:-false}" = "true" ] && common+=(--strict)
[ -n "${INPUT_PROTOCOL_VERSION:-}" ] && common+=(--protocol-version "$INPUT_PROTOCOL_VERSION")

category="${INPUT_SARIF_CATEGORY:-}"
codes=()

# Exit 1 means "a contract failed" only when the tool got far enough to
# write its report; otherwise it is an install failure or a crash, which
# must not be reported as contract failures.
record() {
  local code="$1" report="$2"
  if [ "$code" = 1 ] && [ ! -s "$report" ]; then
    echo "::error::a2a-testbed exited 1 without writing $report (install failure or crash)"
    code=2
  fi
  codes+=("$code")
}

if [ -n "$card" ]; then
  echo "::group::a2a-testbed lint-card $card"
  cat_args=()
  [ -n "$category" ] && cat_args=(--sarif-category "$category/lint")
  "${tool[@]}" lint-card "$card" ${common[@]+"${common[@]}"} ${cat_args[@]+"${cat_args[@]}"} \
    -o "$report_dir/lint.json" -o "$report_dir/lint.sarif" \
    -o "$report_dir/lint.xml" -o "$report_dir/lint.md" \
    -o "$report_dir/lint.badge.json"
  record $? "$report_dir/lint.json"
  echo "::endgroup::"
fi

if [ -n "$url" ]; then
  location="${INPUT_SARIF_LOCATION:-}"
  [ -z "$location" ] && location="${card:-agent-card.json}"
  echo "::group::a2a-testbed conformance $url"
  cat_args=()
  [ -n "$category" ] && cat_args=(--sarif-category "$category/sweep")
  [ -n "${INPUT_RPC_URL:-}" ] && cat_args+=(--rpc-url "$INPUT_RPC_URL")
  "${tool[@]}" conformance "$url" ${common[@]+"${common[@]}"} ${cat_args[@]+"${cat_args[@]}"} \
    --push-receiver "${INPUT_PUSH_RECEIVER:-auto}" --binding "${INPUT_BINDING:-auto}" \
    --timeout "${INPUT_TIMEOUT:-45}" --retries "${INPUT_RETRIES:-1}" \
    --sarif-location "$location" \
    -o "$report_dir/results.json" -o "$report_dir/results.sarif" \
    -o "$report_dir/results.xml" -o "$report_dir/summary.md" \
    -o "$report_dir/results.badge.json"
  record $? "$report_dir/results.json"
  echo "::endgroup::"
fi

summary_file="${GITHUB_STEP_SUMMARY:-/dev/null}"
stages="${ACTION_PATH:-.}/scripts/ci/external_stages.py"

# Optional: the official A2A TCK against the same agent. Its verdicts are
# its own (MUST failures fail the step); a2a-testbed's baseline does not
# apply to them.
if [ "${INPUT_TCK:-false}" = "true" ]; then
  if [ -z "$url" ]; then
    echo "::error::tck: true needs 'url' (the agent to test)"
    codes+=(2)
  else
    ref="${INPUT_TCK_REF:-main}"
    echo "::group::A2A TCK (a2aproject/a2a-tck@$ref) against $url"
    tck_dir="$(mktemp -d "${RUNNER_TEMP:-/tmp}/a2a-tck.XXXXXX")"
    if git init -q "$tck_dir" \
      && git -C "$tck_dir" fetch -q --depth 1 https://github.com/a2aproject/a2a-tck.git "$ref" \
      && git -C "$tck_dir" checkout -q FETCH_HEAD \
      && uv venv -q --python "${INPUT_TCK_PYTHON:-3.15}" "$tck_dir/.venv" \
      && uv pip install -q --python "$tck_dir/.venv/bin/python" -e "$tck_dir"; then
      tck_args=(--sut-host "$url")
      [ -n "${INPUT_TCK_LEVEL-must}" ] && tck_args+=(--level "${INPUT_TCK_LEVEL-must}")
      (cd "$tck_dir" && .venv/bin/python run_tck.py "${tck_args[@]}")
      tck_code=$?
      mkdir -p "$report_dir/tck"
      cp "$tck_dir"/reports/* "$report_dir/tck/" 2>/dev/null
      if [ -s "$report_dir/tck/junitreport.xml" ]; then
        [ "$tck_code" != 0 ] && tck_code=1
      else
        echo "::error::the A2A TCK wrote no report (exit $tck_code)"
        tck_code=2
      fi
      python3 "$stages" tck "$report_dir/tck" >> "$summary_file"
      if [ -s "$report_dir/results.json" ]; then
        python3 "$stages" diff "$report_dir/results.json" "$report_dir/tck" >> "$summary_file"
      fi
      codes+=("$tck_code")
    else
      echo "::error::could not fetch or install the A2A TCK at ref $ref"
      codes+=(2)
    fi
    echo "::endgroup::"
  fi
fi

# Optional: the official MCP conformance suite against an MCP server.
if [ -n "$mcp_url" ]; then
  version="${INPUT_MCP_CONFORMANCE_VERSION:-0.2.0}"
  echo "::group::MCP conformance (@modelcontextprotocol/conformance@$version) against $mcp_url"
  mcp_args=(server --url "$mcp_url" -o "$report_dir/mcp")
  [ -n "${INPUT_MCP_EXPECTED_FAILURES:-}" ] && mcp_args+=(--expected-failures "$INPUT_MCP_EXPECTED_FAILURES")
  npx --yes "@modelcontextprotocol/conformance@$version" "${mcp_args[@]}"
  mcp_code=$?
  python3 "$stages" mcp "$report_dir/mcp" "$report_dir/mcp.xml" >> "$summary_file"
  if [ ! -d "$report_dir/mcp" ]; then
    echo "::error::the MCP conformance suite wrote no results (exit $mcp_code)"
    mcp_code=2
  elif [ "$mcp_code" != 0 ]; then
    mcp_code=1
  fi
  codes+=("$mcp_code")
  echo "::endgroup::"
fi

# Combine: a failure (1) outranks a usage/unreachable error (2), which
# outranks "agent did not answer some checks" (3), which outranks pass.
final=0
for c in ${codes[@]+"${codes[@]}"}; do
  case "$c" in
    1) final=1 ;;
    2) [ "$final" != 1 ] && final=2 ;;
    3) [ "$final" = 0 ] && final=3 ;;
    0) ;;
    *) [ "$final" = 0 ] && final=2 ;;
  esac
done
echo "exit-code=$final" >> "$out"

if compgen -G "$report_dir/*.sarif" > /dev/null; then
  echo "sarif=$report_dir" >> "$out"
fi

# The badge of the live sweep, or of the card lint when only a card was
# checked (shields.io endpoint JSON).
for badge in "$report_dir/results.badge.json" "$report_dir/lint.badge.json"; do
  if [ -f "$badge" ]; then
    echo "badge=$badge" >> "$out"
    break
  fi
done
exit 0
