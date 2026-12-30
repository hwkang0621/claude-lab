# c-tooling

`c-format-guard`: two hooks that keep C and C++ code tidy while Claude Code works on it.

## Install

```
/plugin install c-tooling --marketplace hwkang0621/claude-lab
```

or, with the marketplace already added: `claude plugin install c-tooling@hwkang-claude-lab`.

Install `jq`, `clang-format` and `cppcheck` on the machine where you run Claude Code. A hook whose tool is missing does nothing.

On Windows the hooks run in Git Bash, so install [Git for Windows](https://git-scm.com/downloads/win) too. Then
`winget install jqlang.jq LLVM.LLVM Cppcheck.Cppcheck`, check in a new Git Bash window that `jq`, `clang-format` and
`cppcheck` all print a version (add `C:\Program Files\LLVM\bin` and `C:\Program Files\Cppcheck` to PATH if not),
and start Claude Code again. Windows paths such as `D:\proj\a.c` are converted with `cygpath`.

## What it does

| When | What runs | Result |
|---|---|---|
| After Claude writes or edits a C/C++ file | `clang-format -i --style=file --lines=…` on the lines that the edit added or changed | Those lines are formatted with the project's own `.clang-format`; the rest of the file stays as it is. If anything changed, Claude is told to read the file again before the next edit. |
| Before Claude runs `git commit` (also `git -C <dir> commit`) | `cppcheck --enable=warning --inline-suppr` on the C/C++ files that differ from `HEAD` | Findings stop the commit and are shown to Claude, which can fix them and commit again. |

C/C++ means `.c .h .cc .cpp .cxx .c++ .hpp .hh .hxx .h++ .inl`. Other files are never touched.

Details:

- **Formatting is opt-in per project.** Nothing is formatted unless a `.clang-format` or `_clang-format` file sits in the file's folder or a parent folder. A project without one is left exactly as it is.
- **Only the lines of that edit are formatted.** They come from the diff that Claude Code hands to the hook, not from git, so it works the same outside a repository, and your own uncommitted lines are left alone.
  - A file that Claude creates with the Write tool is formatted whole, since every line is new.
  - An edit that only deletes lines formats nothing. Neither does one whose changed lines Claude Code doesn't report, such as overwriting a file larger than about 10 MB.
  - clang-format works on whole statements and include blocks: a changed line inside a call that spans several lines reformats that call, and an added `#include` sorts the block it is in. `SortIncludes: Never` in `.clang-format` turns the sorting off.
- **cppcheck checks tracked files that changed**, staged or not. A brand-new file that the same command stages (`git add new.c && git commit`) is not seen yet, because the hook runs before the command.
- A false positive can be silenced with a `// cppcheck-suppress <id>` comment, or with a `.cppcheck-suppressions` file at the repository root (passed as `--suppressions-list`).
- If cppcheck itself fails to run, the commit goes ahead.
- Only commits that Claude makes are checked; your own `git commit` in a terminal is not affected.

## Turning it off

- Whole plugin: `claude plugin disable c-tooling@hwkang-claude-lab` (or `/plugin` → disable).
- Only one hook: set an environment variable, for example in `~/.claude/settings.json` or a project's `.claude/settings.json`:

```json
{
  "env": {
    "C_FORMAT_GUARD_DISABLE_FORMAT": "1",
    "C_FORMAT_GUARD_DISABLE_CPPCHECK": "1"
  }
}
```

  Keep only the line for the hook you want off. `C_FORMAT_GUARD_DISABLE_FORMAT` turns formatting off completely, changed lines included.
- Formatting in one project only: don't add a `.clang-format` there (or remove it).
