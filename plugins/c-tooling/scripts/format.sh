#!/usr/bin/env bash
# PostToolUse hook: run clang-format on the C/C++ file Claude just wrote or edited.
# Does nothing (exit 0) when clang-format or jq is missing, or the file is not C/C++,
# or the project has no .clang-format file.
set -u

input="$(cat)"
command -v jq >/dev/null 2>&1 || exit 0
command -v clang-format >/dev/null 2>&1 || exit 0

file="$(printf '%s' "$input" | jq -r '.tool_input.file_path // empty')"
[ -n "$file" ] && [ -f "$file" ] || exit 0

case "$file" in
  *.c|*.h|*.cc|*.cpp|*.cxx|*.hpp|*.hh) ;;
  *) exit 0 ;;
esac

# Only format inside projects that opted in with a .clang-format file.
dir="$(dirname "$file")"
while [ "$dir" != "/" ]; do
  if [ -f "$dir/.clang-format" ]; then
    clang-format -i --style=file "$file" || true
    exit 0
  fi
  dir="$(dirname "$dir")"
done
exit 0
