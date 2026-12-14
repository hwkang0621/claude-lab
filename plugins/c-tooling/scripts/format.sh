#!/usr/bin/env bash
# c-format-guard, PostToolUse hook (Write/Edit):
# run clang-format on the C/C++ file Claude just wrote or edited.
#
# Stays quiet (exit 0, no output) when:
#   - jq or clang-format is not installed
#   - the file is not C/C++
#   - no .clang-format or _clang-format file sits in the file's folder or a parent
#   - C_FORMAT_GUARD_DISABLE_FORMAT=1 is set
# When the file changed, it tells Claude so it re-reads the file before the next edit.
set -u

input="$(cat)"
[ "${C_FORMAT_GUARD_DISABLE_FORMAT:-0}" = "1" ] && exit 0
command -v jq >/dev/null 2>&1 || exit 0
command -v clang-format >/dev/null 2>&1 || exit 0

file="$(printf '%s' "$input" | jq -r '.tool_input.file_path // empty' 2>/dev/null)"
[ -n "$file" ] && [ -f "$file" ] || exit 0

case "$file" in
  *.c|*.h|*.cc|*.cpp|*.cxx|*.c++|*.hpp|*.hh|*.hxx|*.h++|*.inl) ;;
  *) exit 0 ;;
esac

# Only format inside projects that opted in with their own style file.
has_style=0
dir="$(cd "$(dirname "$file")" && pwd)"
while :; do
  if [ -f "$dir/.clang-format" ] || [ -f "$dir/_clang-format" ]; then
    has_style=1
    break
  fi
  [ "$dir" = "/" ] && break
  dir="$(dirname "$dir")"
done
[ "$has_style" = "1" ] || exit 0

before="$(cksum < "$file")"
# --style=file uses the nearest .clang-format; a failure leaves the file as it was.
clang-format -i --style=file "$file" >/dev/null 2>&1 || exit 0
after="$(cksum < "$file")"

if [ "$before" != "$after" ]; then
  jq -n --arg f "$file" '{
    hookSpecificOutput: {
      hookEventName: "PostToolUse",
      additionalContext: ("c-format-guard reformatted " + $f + " with clang-format (project .clang-format). Read the file again before editing it.")
    }
  }'
fi
exit 0
