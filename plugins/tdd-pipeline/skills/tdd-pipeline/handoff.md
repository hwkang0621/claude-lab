# Hand-off documents

Every step writes one file in `.tdd/<run-id>/`. The front matter (YAML between `---` lines) is for the skill
and the scripts; the body is short and for the next agent. Criterion sentences live only in the spec files;
hand-off documents refer to them by ID.

| File | Written by | Front matter | Body | Max |
|---|---|---|---|---|
| `00-task.md` | `state.py start` | `goal`, `mode`, `spec_dir`, `build_command`, `test_command`, optional `test_patterns`, `second_reviewer` and `confirm_spec` | the request, word for word | 60 lines |
| `01-design.md` | designer | `stage`, `status` (ready/blocked), `spec_files`, `criteria` (id, change, test_hint), `files` (at most 3 in the role-split modes; single and reviewed list every file), `functions`, `new_functions`, `build_command`, `test_command` | cause, change, what not to change | 120 lines |
| `02-design-review.md` | design-reviewer, saved by the SubagentStop hook | `verdict` (approve/revise), `issues` | one reason per issue | 40 lines |
| `spec-trace.md` | `spec_trace.py` | `added`, `changed`, `removed`, `deleted_without_mark`, `reused`, `retest`, `uncovered` | fixed note | |
| `03-tests.md` | test-writer; `red` added by `run_tests.py red` | `test_files`, `test_map` (ID to test names), `new_test_command`, `red` (yes/no/build-error/timeout), `red_after_review` (reviewed mode, when the review led to new tests) | what each test checks | 40 lines |
| `04-impl.md` | implementer | `changed_files`, `round` | why each change | 40 lines |
| `05-test-result.md` | `run_tests.py green` (the SubagentStop hook in locked and lean) | `status` (pass/fail), `round`, `failed`, `regressions`, `restored_tests`, `logs` | first failure, at most 40 lines | 60 lines |
| `05-test-check.md` | test-checker (subagent mode), saved by the hook | `status`, `failed` | failing output | 60 lines |
| `05-test-check-red.md` | the hook, from the first test-checker run in the red phase (subagent mode); also writes `red` into `03-tests.md` | `status`, `failed` | failing output | 60 lines |
| `06-code-review.md` | code-reviewer, or final-reviewer in reviewed mode; saved by the hook. With a second reviewer: review-merger, or a copy of `06-review-1.md` when the second review failed | `verdict` (ready/fix/rework), `second_review` (`failed: <reason>`) | `file:line — problem — how to fix`; merged: also which review said it, `dropped:` and `undecided:` | 60 lines |
| `06-review-1.md`, `06-review-2.md` | with a second reviewer: final-reviewer (saved by the hook), and the other model (saved by `second_review.py`) | `verdict` | as above | 60 lines |

Other files in the run folder: `phase` (current step), `counters.json` (rounds, blocked and restored test
edits), `spec-base/` (the spec as it was at the start), `spec-agreed/` (with `confirm_spec`: the spec as the user
last agreed to it), `tests.sha256`, `tests.stat` and `snapshot/` (the locked tests), `rejected/` (test files added during the fix),
`diff.patch` (what the reviewer read), `diff-after-review.patch` (if the diff is written again after the review),
`second-review.json` (state of the background review), `logs/` (full output).

## New functions

`new_functions` in `01-design.md` lists the functions and C++ methods the fix adds. A test that does not build only
because one of them is missing counts as red. Write `stop` or `Timer::stop`; only the last name is compared.
Everything else that does not build is `build-error`. That includes a call with new arguments to a method that already
exists, and a missing C++ method when clang builds the tests: only g++ messages are read for methods.
A call with template arguments (`t.stop<int>(1)`) counts as red too. Store its result in a variable first when a
CHECK-like macro goes around it: inside some macros g++ reports more errors and the result is `build-error`.

## Spec files

`specs/<feature>.md` in the project (the folder is `spec_dir` in `00-task.md`). Criteria are list lines:

```
- NET-003: a zero-length attribute is accepted and parsed as empty
- NET-002 (removed): attributes longer than 64 bytes are truncated
```

An ID is `<AREA>-<number>`. A number is never reused, so a dropped criterion keeps its line with
`(removed)`. One criterion is one behaviour that one test can check. If the project already has a spec
format with IDs, keep it and point `spec_dir` at it (`state.py start --spec-dir docs/spec`). It must be a folder with
only the spec files; the project folder itself is refused.

## Tests

Each test carries the IDs it checks in a comment: `/* spec: NET-003 */`, `// spec: NET-003, NET-004`.
`spec_trace.py` uses these to find tests to rewrite when a criterion changes and criteria with no test.

Test files are the files listed in `03-tests.md` plus every file matching the test patterns (default
`tests/**`, `test_*.c`, `*_test.c`, `*_test.cc`). For another layout the project lists its patterns in
`.tdd/test-patterns`, one per line; `state.py start` copies them to `test_patterns` in `00-task.md`, where they replace
the defaults. Built objects, binaries and files git ignores are not test files, unless `03-tests.md` lists them.

## Modes

| Mode | Measurement configuration | Agents | Test lock and test script |
|---|---|---|---|
| `locked` | 4 | designer, design-reviewer, test-writer, implementer, code-reviewer | yes |
| `lean` | 5 | designer, test-writer, implementer | yes |
| `single` (default) | 2 | none, one context | yes (by phase) |
| `reviewed` | 6 | final-reviewer, after the tests pass; with a second reviewer also review-merger | yes (by phase) |
| `subagent` | 3 | designer, design-reviewer, implementer (tests, then fix), test-checker, code-reviewer | no |

Configuration 1 of SPEC-004 is the plugin turned off. Pick a mode for a project with `echo lean > .tdd/mode`.
