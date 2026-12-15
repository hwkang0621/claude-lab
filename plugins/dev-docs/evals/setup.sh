#!/usr/bin/env bash
# CI setup for dev-docs evals (run by .github/workflows/evals.yml before `claude plugin eval`).
# Builds the fixture index, tells the workflow where it is (claude plugin eval gives each run its own
# HOME, so ~/.cache is not shared with this script), and starts the server once so uv has the MCP SDK
# cached before Claude Code starts it.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
index="${RUNNER_TEMP:-/tmp}/dev-docs-index"
DEV_DOCS_INDEX="$index" python3 -I "$here/server/devdocs_cli.py" index --config "$here/tests/fixtures/dev-docs.toml"
# KEY=VALUE lines that the workflow passes to `claude plugin eval`.
if [ -n "${EVAL_ENV_FILE:-}" ]; then echo "DEV_DOCS_INDEX=$index" >> "$EVAL_ENV_FILE"; fi
DEV_DOCS_INDEX="$index" uv run --quiet --script "$here/server/devdocs_server.py" --selftest
