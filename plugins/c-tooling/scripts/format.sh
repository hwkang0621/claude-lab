#!/usr/bin/env bash
# c-format-guard, PostToolUse hook (Write/Edit):
# run clang-format on the lines of a C/C++ file that Claude just wrote or edited. Other lines stay as they are.
#
# The lines come from the edit's own diff in the hook input (tool_response.structuredPatch), not from git, so this
# also works outside a repository and leaves your own uncommitted lines alone. A file that the Write tool just
# created is formatted whole.
#
# Stays quiet (exit 0, no output) when:
#   - jq or clang-format is not installed
#   - the file is not C/C++
#   - no .clang-format or _clang-format file sits in the file's folder or a parent
#   - the edit only deleted lines, or the hook input doesn't say which lines changed
#   - C_FORMAT_GUARD_DISABLE_FORMAT=1 is set
# When the file changed, it tells Claude so it re-reads the file before the next edit.
set -u

# On Windows (Git Bash) Claude Code passes paths like D:\proj\a.c. Turn them into /d/proj/a.c so dirname,
# the parent-folder walk and the "/*" absolute-path check work. Other paths are left as they are.
to_posix() {
  case "$1" in
    [A-Za-z]:[\\/]*)
      if command -v cygpath >/dev/null 2>&1; then
        cygpath -u "$1"
        return
      fi
      ;;
  esac
  printf '%s' "$1"
}

input="$(cat)"
[ "${C_FORMAT_GUARD_DISABLE_FORMAT:-0}" = "1" ] && exit 0
command -v jq >/dev/null 2>&1 || exit 0
command -v clang-format >/dev/null 2>&1 || exit 0

file="$(printf '%s' "$input" | jq -r '.tool_input.file_path // empty' 2>/dev/null)"
orig_file="$file"
file="$(to_posix "$file")"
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

# "all" for a new file, otherwise one --lines=<first>:<last> per run of added lines ("+" in the diff), all on one
# line of output. Empty when nothing was added or the diff is missing.
lines="$(printf '%s' "$input" | jq -r '
  .tool_response
  | if type != "object" then empty
    elif .type == "create" then "all"
    else
      [ .structuredPatch[]?
        | foreach .lines[] as $l ({next: .newStart};
            .added = null
            | if $l[0:1] == "+" then .added = .next | .next += 1
              elif $l[0:1] == "-" or $l[0:1] == "\\" then .
              else .next += 1 end;
            .added // empty) ]
      | reduce .[] as $n ([];
          if length > 0 and .[-1][1] == $n - 1 then .[-1][1] = $n else . + [[$n, $n]] end)
      | map("--lines=\(.[0]):\(.[1])") | join(" ")
    end' 2>/dev/null)"
lines="${lines//$'\r'/}"   # jq.exe on Windows ends its output with \r\n
[ -n "$lines" ] || exit 0
[ "$lines" = "all" ] && lines=""

before="$(cksum < "$file")"
# --style=file uses the nearest .clang-format; a failure leaves the file as it was.
# $lines is unquoted on purpose: it holds only --lines=N:N words.
# shellcheck disable=SC2086
clang-format -i --style=file $lines "$file" >/dev/null 2>&1 || exit 0
after="$(cksum < "$file")"

if [ "$before" != "$after" ]; then
  jq -n --arg f "$orig_file" '{
    hookSpecificOutput: {
      hookEventName: "PostToolUse",
      additionalContext: ("c-format-guard reformatted the lines you just changed in " + $f + " with clang-format (project .clang-format). Read the file again before editing it.")
    }
  }'
fi
exit 0
