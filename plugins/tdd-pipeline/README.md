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
2. `spec_trace.py` lists tests tied to changed criteria and criteria without tests.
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
  get wrong; "ready" is not proof.
- `locked`: role-split agents (designer, design-reviewer, test-writer, implementer, code-reviewer), each in a
  fresh context, with the same lock and scripts. A SubagentStop hook runs the tests when the implementer stops
  and sends failures back.
- `lean`: `locked` without the two reviewers.
- `subagent`: the common subagent setup kept for measurement: agents only, no lock, a Haiku `test-checker`
  instead of the script.

Set one with `echo locked > .tdd/mode` in the project, or name it in the request.

## Requirements

- Python 3 (standard library only) on PATH as `python3`, `python` or `py -3`; the hooks start it through
  `scripts/py.sh`, which needs bash (Git Bash on Windows; not tried on Windows yet).
- git, for the diff the code reviewer reads.
- The project's own build and test commands; the designer finds them or you give them in the request.

## Scripts

All in `scripts/`, run with `python3 -I`: `state.py` (run state, phase, diff, report), `run_tests.py`
(red and green checks), `snapshot_tests.py` (lock and restore tests), `spec_trace.py` (criteria to tests),
`guard_tests.py` (PreToolUse hook), `subagent_stop.py` (SubagentStop hook). Unit tests:
`python3 -I tests/test_<name>.py` (CI runs them in `validate.yml`).

## Cases

`cases/` holds the cases for running the pipeline for real (SPEC-004 stage 3): a self-written MTU parser and
seven fixes from public projects (iproute2, libnl), each with a task, a short spec, and a hidden test that the
run never sees. No project code is stored, only the repository URL and commit hashes. They are run with
`claude -p` by `.github/workflows/tdd-pipeline-run.yml`, and `.github/scripts/tdd_case.py verify <case>`
checks a case without Claude: its hidden test must fail before the real fix and pass after it.
