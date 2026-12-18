#!/usr/bin/env bash
# CI setup for dev-docs evals (run by .github/workflows/evals.yml before `claude plugin eval`).
# claude plugin eval gives each run its own HOME and does not pass our environment to the server, so
# the default ~/.cache index and DEV_DOCS_INDEX are both out of reach there. This builds the fixture
# index and, with --patch-mcp, points the server at it with `--index` in the .mcp.json of the plugin
# copy under test (the workflow evaluates a copy under /tmp; never run --patch-mcp on your checkout).
# It also starts the server once so uv has the MCP SDK cached before Claude Code starts it.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
index="${RUNNER_TEMP:-/tmp}/dev-docs-index"
DEV_DOCS_INDEX="$index" python3 -I "$here/server/devdocs_cli.py" index --config "$here/tests/fixtures/dev-docs.toml"
if [ "${1:-}" = "--patch-mcp" ] || [ "${EVAL_PATCH_MCP:-}" = 1 ]; then
  python3 -I - "$here/.mcp.json" "$index" <<'PY'
import json, sys
path, index = sys.argv[1], sys.argv[2]
with open(path) as f:
    cfg = json.load(f)
args = cfg["mcpServers"]["devdocs"]["args"]
if "--index" not in args:
    args += ["--index", index]
with open(path, "w") as f:
    json.dump(cfg, f, indent=2)
print(f"{path}: server uses --index {index}")
PY
fi
uv run --quiet --script "$here/server/devdocs_server.py" --index "$index" --selftest
