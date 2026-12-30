#!/usr/bin/env bash
# Run one of this plugin's Python scripts with whichever Python 3 is on PATH (python3, python, or py -3 on
# Windows with Git Bash). Hooks call it as: py.sh <script.py> [args...]
# Fast path: with no run under .tdd/ the hooks have nothing to do, so skip starting Python.
if [ -n "${CLAUDE_PROJECT_DIR:-}" ] && [ ! -f "$CLAUDE_PROJECT_DIR/.tdd/current" ]; then
  case "${1:-}" in guard_tests.py|subagent_stop.py|spec_answer.py) exit 0 ;; esac
fi
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
script="$1"
shift
case "$script" in
  *[!A-Za-z0-9_.-]*|"") echo "py.sh: bad script name" >&2; exit 0 ;;
esac
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(sys.version_info[0] != 3)' >/dev/null 2>&1; then
    exec "$py" -I "$here/$script" "$@"
  fi
done
if command -v py >/dev/null 2>&1; then
  exec py -3 -I "$here/$script" "$@"
fi
# No Python: let the tool call through rather than block all work; the skill checks Python before a run.
echo "tdd-pipeline: no Python 3 found, hook skipped" >&2
exit 0
