#!/usr/bin/env bash
# c-format-guard, PreToolUse hook (Bash):
# before Claude runs `git commit`, run cppcheck on the C/C++ files that changed.
# Findings block the commit (exit 2) and are shown to Claude so it can fix them.
#
# Stays quiet (exit 0, no output) when:
#   - jq, git or cppcheck is not installed
#   - the command is not a git commit, or the folder is not a git work tree
#   - no C/C++ file changed
#   - C_FORMAT_GUARD_DISABLE_CPPCHECK=1 is set
#
# Files checked: tracked files that differ from HEAD (staged or not). Files that
# the same command stages for the first time (`git add new.c && git commit`) are
# not seen yet, because the hook runs before the command.
#
# Optional, per repository: a `.cppcheck-suppressions` file at the repo root is
# passed with --suppressions-list. `// cppcheck-suppress <id>` comments also work.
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
[ "${C_FORMAT_GUARD_DISABLE_CPPCHECK:-0}" = "1" ] && exit 0
command -v jq >/dev/null 2>&1 || exit 0
command -v git >/dev/null 2>&1 || exit 0
command -v cppcheck >/dev/null 2>&1 || exit 0

cmd="$(printf '%s' "$input" | jq -r '.tool_input.command // empty' 2>/dev/null)"
cwd="$(printf '%s' "$input" | jq -r '.cwd // empty' 2>/dev/null)"
cwd="$(to_posix "$cwd")"
[ -n "$cmd" ] || exit 0
[ -n "$cwd" ] && [ -d "$cwd" ] || cwd="$PWD"

# Match `git commit` and `git -C <dir> commit` (also after ;, &&, || or a pipe).
re='(^|[;&|[:space:]])git([[:space:]]+-C[[:space:]]+([^[:space:];&|]+))?([[:space:]]+-c[[:space:]]+[^[:space:];&|]+)*[[:space:]]+commit([[:space:]]|$)'
[[ "$cmd" =~ $re ]] || exit 0
gitdir="${BASH_REMATCH[3]:-}"
if [ -n "$gitdir" ]; then
  gitdir="${gitdir%\"}"; gitdir="${gitdir#\"}"
  gitdir="${gitdir%\'}"; gitdir="${gitdir#\'}"
  gitdir="$(to_posix "$gitdir")"
  case "$gitdir" in
    /*) ;;
    *) gitdir="$cwd/$gitdir" ;;
  esac
else
  gitdir="$cwd"
fi
[ -d "$gitdir" ] || exit 0

top="$(git -C "$gitdir" rev-parse --show-toplevel 2>/dev/null)" || exit 0

if git -C "$top" rev-parse --verify -q HEAD >/dev/null 2>&1; then
  changed="$(git -C "$top" diff HEAD --name-only --diff-filter=ACMR 2>/dev/null)"
else
  changed="$(git -C "$top" diff --cached --name-only --diff-filter=ACMR 2>/dev/null)"
fi

files=()
while IFS= read -r f; do
  [ -n "$f" ] || continue
  case "$f" in
    *.c|*.h|*.cc|*.cpp|*.cxx|*.c++|*.hpp|*.hh|*.hxx|*.h++|*.inl) ;;
    *) continue ;;
  esac
  [ -f "$top/$f" ] && files+=("$top/$f")
done <<< "$changed"
[ "${#files[@]}" -gt 0 ] || exit 0

args=(--enable=warning --inline-suppr --quiet --error-exitcode=1
      --template='{file}:{line}: {severity}: {message} [{id}]')
[ -f "$top/.cppcheck-suppressions" ] && args+=("--suppressions-list=$top/.cppcheck-suppressions")

out="$(cppcheck "${args[@]}" "${files[@]}" 2>&1)"
rc=$?
[ "$rc" -eq 1 ] || exit 0   # 0 = clean; anything else = cppcheck itself failed, stay out of the way

{
  echo "c-format-guard: cppcheck found problems in the files being committed, so the commit was stopped."
  echo "Fix them, or suppress a false positive with a '// cppcheck-suppress <id>' comment, then commit again."
  echo
  printf '%s\n' "$out" | head -n 50
} >&2
exit 2
