# tdd-pipeline

A test-first workflow for small C/C++ bug fixes and features (role-split modes: 1 to 3 files), split into agents that only see
files, with the parts that need no judgement done by hooks and scripts. Design and measurement plan:
[SPEC-004](../../docs/specs/SPEC-004-tdd-pipeline.md).

```
/plugin install tdd-pipeline --marketplace hwkang0621/claude-lab
```

Ask for a fix test-first ("fix this with the tdd-pipeline", "TDD로 고쳐 줘"), or run `/tdd-pipeline:tdd-pipeline`.

## Flow (default mode `single`)

One session does each step in order; the scripts and hooks keep it honest.

1. Find the cause, update the criteria in `specs/<feature>.md` and write `01-design.md`.
2. `spec_trace.py` lists tests tied to changed criteria and criteria without tests. If you asked for it, the run stops
   here until you confirm the changed criteria (see below).
3. Write tests marked `/* spec: ID */`; `run_tests.py red` checks they fail on the current code.
4. `snapshot_tests.py` locks the tests. Change the source; a PreToolUse hook refuses test edits, and test files
   changed anyway are put back from the snapshot and the round fails.
5. `run_tests.py green` builds and runs the new tests and the suite, up to 3 rounds.
6. The run ends with a `TDD RESULT ...` line.

Hand-offs are files in `.tdd/<run-id>/` (added to `.git/info/exclude`); formats are in
`skills/tdd-pipeline/handoff.md`. The hooks do nothing unless a run is active, so the plugin does not change
other work.

## Why single is the default

SPEC-004 measured four setups on real fix commits from iproute2 and libnl (24 runs, Sonnet). Every setup fixed
every case. One context with the test lock left the same red-checked tests and spec criteria as the role-split
pipelines for about half the cost, so the lock, not the split, is what pays
([ADR 0012](../../docs/adr/0012-tdd-pipeline-measurement-results.md)). For a small bug with a clear symptom,
plain Claude without this plugin is cheaper still; use the plugin when you want the test and the spec left
behind.

## Other modes

- `reviewed`: `single`, then one read-only review by an agent that sees the request, the spec and the diff but
  not the author's design notes. If it finds something, the session fixes tests and code once more. On four
  harder cases it caught two real errors that the locked tests let through and missed the same two in the other
  repeat ([ADR 0013](../../docs/adr/0013-tdd-pipeline-final-review.md)). Use it for changes that are costly to
  get wrong; "ready" is not proof. Another model can review as well, see below.
- `locked`: role-split agents (designer, design-reviewer, test-writer, implementer, code-reviewer), each in a
  fresh context, with the same lock and scripts. A SubagentStop hook runs the tests when the implementer stops
  and sends failures back.
- `lean`: `locked` without the two reviewers.
- `subagent`: the common subagent setup kept for measurement: agents only, no lock, a Haiku `test-checker`
  instead of the script.

Set one with `echo locked > .tdd/mode` in the project, or name it in the request.

## Which model does the design

It depends on who does the design in that mode:

| Mode | Who designs | Model |
|---|---|---|
| `single` (default), `reviewed` | the session itself | the model the session runs on; the design agents are not called |
| `locked` | `designer`, checked by `design-reviewer` | Opus for both |
| `lean` | `designer` | Opus |
| `subagent` | `designer`, checked by `design-reviewer` | Opus for both |

For a hard design in `single` or `reviewed`, switch with `/model opus` before you start. The session also writes the
tests and the fix, so those run on Opus too. In every mode the other agents stay on Sonnet (`test-checker` on
Haiku); the model is the `model:` line in each file under `agents/`.

A wrong design makes every later step wrong, which is why the two design agents are on Opus. **Whether Opus designs
better here has not been measured**, and it costs twice as much per token as Sonnet
([ADR 0021](../../docs/adr/0021-tdd-pipeline-opus-design-agents.md)).

## A second reviewer on another model

In `reviewed` mode another model can review the same change through [opencode](https://opencode.ai) 2. It and
Claude do not see each other's review; a fresh Claude agent then checks both in the code and makes one list.
Findings it leaves out stay in the list with the reason.

```
mkdir -p .tdd
echo reviewed > .tdd/mode
echo myprovider/my-model > .tdd/second-reviewer    # as `opencode models` prints it
```

or name the model in the request. There is no default: **the code goes to the model you name**, so name one that
may see it. `--second-reviewer none` leaves it out for one run.

- **What it sees:** a copy of the project made for the review (tracked files and new files git does not ignore),
  the request, the spec and the diff. Not the author's notes, and not files git ignores.
- **What it may do:** read, grep and glob in that copy. If another tool ran, the review is thrown away.
- **When it fails** (error, usage limit, no verdict, more than 900 seconds; `TDD_SECOND_REVIEW_TIMEOUT` changes
  that): the run goes on with Claude's review, and the report and `second_review=failed` say so.
- **What it costs:** the other model's review and one more Claude agent, about as much as Claude's review again.

Why it works this way: on eight reviews of diffs with a known error, a free model caught four and Claude two at
effort `high`; on correct diffs the free model also reported two errors that were none. Merging lost nothing that either had
caught and dropped both false ones. Letting the two models talk first gave the same result and took longer
([ADR 0018](../../docs/adr/0018-other-model-review-option.md)). The numbers are small and from one model, so
measure the model you use before you rely on it.

## Confirm the spec before the tests

By default the run writes and locks tests for the criteria it just wrote, so a misread request ends up in the spec
and in the tests. With this option a run that changed the spec stops first, shows you the changed criteria and goes on
only when you confirm. Off unless you turn it on:

```
mkdir -p .tdd
echo on > .tdd/confirm-spec
```

or say it in the request ("show me the spec first"). `--confirm-spec off` leaves it out for one run. It works in every
mode but `subagent`.

- **What you see:** the added, changed and removed criteria word for word, then a question with `Confirm`, `Change`
  and `Stop`. You can also type what to change; you are asked again about the corrected text.
- **When it does not stop:** the spec is as it was, apart from spaces and the order of criteria.
- **What counts as a yes:** only `Confirm` (or `확인`) on that question. A hook records it; until then the scripts
  refuse the next steps and the test files. Typed words, a closed question and one that timed out are no yes.
- **Later changes** to the spec in the same run are asked about in the same way.
- **Unattended runs** (`claude -p`) have nobody to ask and end as `blocked`. The changed spec stays in the project,
  and the next run with the option on asks about it.

The stop catches mistakes; it is not a sandbox. A Bash command that runs another program can still write under
`.tdd/`. Why it works this way: [ADR 0023](../../docs/adr/0023-tdd-pipeline-confirm-spec.md).

## Which files are tests

Test files are locked during the fix and read for their `/* spec: ID */` comments. By default they are `tests/**`,
`test_*.c`, `*_test.c` and `*_test.cc`, plus the files the run lists in `03-tests.md`. For another layout, list the
patterns of the project:

```
mkdir -p .tdd
echo 'test/**' > .tdd/test-patterns
```

One pattern per line, relative to the project folder; empty lines and lines that start with `#` are skipped. **The
list replaces the defaults**, so repeat the ones you still need. It is read when a run starts.

- `test/**`: everything in a `test` folder at any depth, also `lib/test/`.
- `*_test.cpp`: files of that name in any folder.
- `src/*/check_*.c`: a path from the project folder; `*` also matches `/`.

A pattern that could never match, such as `test/` or `/test/**`, stops the start with the reason. So does a file that is
not UTF-8, here and for the other files under `.tdd/`: `>` in Windows PowerShell 5.1 writes UTF-16.

**Let git ignore the build folder** (`.gitignore` or `.git/info/exclude`). `test/**` also matches `build/test/`, and
files git ignores are left out. Otherwise the text files a build writes there, such as those of CMake, are locked as
tests and the next build fails the round.

If a test was changed during the fix anyway, it is put back and every locked file gets a new modification time. The
next build then compiles all tests again, once, so that nothing built from the changed test is left. A test that was
changed, built and already put back by hand, for example with `mv`, is noticed by its change time and gets the same
rebuild; the round itself then does not count as failed. On Windows every round rebuilds the tests, since that time is
not available there.

## New functions and C++ methods

A new test may call a function that does not exist yet. The red check accepts that build error only for the names under
`new_functions` in `01-design.md`: `stop` or `Timer::stop`, where only the last name is compared. For C++ methods it
reads the messages of g++, not of clang. A call with new arguments to a method that already exists stays a build error.

## Requirements

- Python 3 (standard library only) on PATH as `python3`, `python` or `py -3`; the hooks start it through
  `scripts/py.sh`, which needs bash (Git Bash on Windows; not tried on Windows yet).
- git, for the diff the code reviewer reads.
- opencode 2 with a model it can reach, only for a second reviewer. Tried with 2.6.7 on Linux.
- The project's own build and test commands; the designer finds them or you give them in the request.

## Scripts

All in `scripts/`, run with `python3 -I`: `state.py` (run state, phase, diff, report), `run_tests.py`
(red and green checks), `snapshot_tests.py` (lock and restore tests), `spec_trace.py` (criteria to tests),
`second_review.py` (the review by another model), `spec_confirm.py` (the spec change that waits for you),
`guard_tests.py` (PreToolUse hook), `spec_answer.py` (PostToolUse hook), `subagent_stop.py` (SubagentStop hook). Unit
tests:
`python3 -I tests/test_<name>.py` (CI runs them in `validate.yml`).

## Cases

`cases/` holds the cases for running the pipeline for real (SPEC-004 stage 3): a self-written MTU parser and
seven fixes from public projects (iproute2, libnl), each with a task, a short spec, and a hidden test that the
run never sees. No project code is stored, only the repository URL and commit hashes. They are run with
`claude -p` by `.github/workflows/tdd-pipeline-run.yml`, and `.github/scripts/tdd_case.py verify <case>`
checks a case without Claude: its hidden test must fail before the real fix and pass after it.

The recorded results used `claude-sonnet-5-5` for every agent (`test-checker`: Haiku). A `locked`, `lean` or
`subagent` run now designs on Opus, so do not compare it with them directly. To repeat the recorded setup, run from
a branch that sets the `model:` lines to `claude-sonnet-5-5`: the alias `sonnet` moves to newer versions.
