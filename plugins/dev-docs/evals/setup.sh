#!/usr/bin/env bash
# CI setup for dev-docs evals (run by .github/workflows/evals.yml before `claude plugin eval`).
# Builds the fixture index where the server looks by default and in $DEV_DOCS_INDEX, and starts the
# server once so uv has the MCP SDK cached before Claude Code starts it.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
index="${RUNNER_TEMP:-/tmp}/dev-docs-index"
python3 -I "$here/server/devdocs_cli.py" index --config "$here/tests/fixtures/dev-docs.toml"
DEV_DOCS_INDEX="$index" python3 -I "$here/server/devdocs_cli.py" index --config "$here/tests/fixtures/dev-docs.toml"
if [ -n "${GITHUB_ENV:-}" ]; then echo "DEV_DOCS_INDEX=$index" >> "$GITHUB_ENV"; fi
DEV_DOCS_INDEX="$index" uv run --quiet --script "$here/server/devdocs_server.py" --selftest
