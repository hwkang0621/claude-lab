# tdd-pipeline

A test-first workflow for small C/C++ bug fixes and features (1 to 3 files), split into agents that only see
files, with the parts that need no judgement done by hooks and scripts. Design and measurement plan:
[SPEC-004](../../docs/specs/SPEC-004-tdd-pipeline.md).

```
/plugin install tdd-pipeline --marketplace hwkang0621/claude-lab
```

Ask for a fix test-first ("fix this with the tdd-pipeline", "TDD로 고쳐 줘"), or run `/tdd-pipeline:tdd-pipeline`.

## Flow (default mode `locked`)

1. `designer` finds the cause, updates the criteria in `specs/<feature>.md` and writes `01-design.md`.
2. `design-reviewer` (read-only) approves or asks for a revision, at most twice.
3. `spec_trace.py` lists tests tied to changed criteria and criteria without tests.
4. `test-writer` writes tests marked `/* spec: ID */`; `run_tests.py red` checks they fail on the current code.
5. `snapshot_tests.py` locks the tests. `implementer` changes the source; a PreToolUse hook refuses test edits,
   and a SubagentStop hook runs the tests and sends failures back, up to 3 rounds. Test files changed anyway
   are put back from the snapshot and the round fails.
6. `code-reviewer` (read-only) checks the diff against the spec; one fix round at most.
7. The run ends with a `TDD RESULT ...` line.

Hand-offs are files in `.tdd/<run-id>/` (added to `.git/info/exclude`); formats are in
`skills/tdd-pipeline/handoff.md`. The hooks do nothing unless a run is active, so the plugin does not change
other work.

Other modes, for the SPEC-004 comparison: `lean` (no reviewers), `single` (one context, same scripts and lock),
`subagent` (agents only, no lock, a Haiku `test-checker` instead of the script). Set one with
`echo lean > .tdd/mode` in the project.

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
three fixes from public projects (iproute2, libnl), each with a task, a short spec, and a hidden test that the
run never sees. No project code is stored, only the repository URL and commit hashes. They are run with
`claude -p` by `.github/workflows/tdd-pipeline-run.yml`, and `.github/scripts/tdd_case.py verify <case>`
checks a case without Claude: its hidden test must fail before the real fix and pass after it.
