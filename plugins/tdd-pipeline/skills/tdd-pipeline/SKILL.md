---
name: tdd-pipeline
description: Fix a C/C++ bug or add a small feature test-first with role-split agents - design against spec criteria, design review, tests that must fail first, tests locked during the fix, scripted test runs, code review against the spec. Use when the user asks to fix a bug or add a small feature test-first, with TDD, with the tdd-pipeline, or against spec criteria in specs/. Not for large features, refactors or questions.
allowed-tools:
  - Read
  - Glob
  - Grep
  - Agent
  - Bash(python3 "${CLAUDE_SKILL_DIR}/../../scripts/*)
  - Bash(python "${CLAUDE_SKILL_DIR}/../../scripts/*)
  - Bash(py -3 "${CLAUDE_SKILL_DIR}/../../scripts/*)
---

# Test-first pipeline

You run the pipeline; the agents do the work. Each agent starts with a fresh context and gets only files, so
the tests cannot be shaped by how the fix was thought out, and the tests cannot be changed to fit the fix.
Scripts do what needs no judgement: they keep the run state, check that new tests fail, lock the tests, and
run them.

The scripts are in `${CLAUDE_SKILL_DIR}/../../scripts/`; commands below give the full path. Use `python3`
(on Windows without it: `python` or `py -3`). Run every command from the project root. The document
formats are in `handoff.md` beside this file; you do not need to read it to run the pipeline.

## Rules for you

- Pass agents the run folder and one sentence of instruction, exactly as written below. Do not add your own
  reading of the bug, the code or the tests (except in subagent mode, see the end).
- Do not read source files or test files (except in single and reviewed mode, where you do the work). Read the run state with `python3 "${CLAUDE_SKILL_DIR}/../../scripts/state.py" status`, which prints
  only the front matter of each hand-off document.
- Call agents by their full name: `tdd-pipeline:designer`, `tdd-pipeline:design-reviewer`,
  `tdd-pipeline:test-writer`, `tdd-pipeline:implementer`, `tdd-pipeline:code-reviewer`,
  `tdd-pipeline:test-checker`, `tdd-pipeline:final-reviewer`, `tdd-pipeline:review-merger`.
- Call every agent in the foreground (`run_in_background: false`): the next step needs what it writes. Never schedule
  a wake-up; no step needs one, and a leftover one keeps the session open after the run is done.
- Set the phase before each step (`python3 "${CLAUDE_SKILL_DIR}/../../scripts/state.py" phase <name>`); the hooks use it.
- Stop at the first limit you reach with `python3 "${CLAUDE_SKILL_DIR}/../../scripts/state.py" finish --blocked "<reason>"`, and tell the user
  the reason. Do not work around a limit yourself.

## 1. Start

```
python3 "${CLAUDE_SKILL_DIR}/../../scripts/state.py" start --goal - [--build "<cmd>"] [--test "<cmd>"] <<'EOF'
<the user's request, word for word>
EOF
```

Pass `--build` and `--test` only when the user gave the commands. Keep `run_dir` and `mode` from the JSON
it prints. The mode comes from `.tdd/mode` in the project (default `single`); when the user names one, pass
`--mode <name>`: `single` (default), `reviewed`, `locked`, `lean`, `subagent`. Follow the section for the mode.

When the user asks for a review by another model too and names it, pass `--second-reviewer <provider/model>` with
`--mode reviewed`; without a name, ask for it and do not pick one, since the code goes to that model. A project
can keep the name in `.tdd/second-reviewer`; `--second-reviewer none` leaves it out for one run. If the JSON
holds `second_reviewer`, follow "With a second reviewer" in section 4.

When the user wants to check the spec before the tests are written, pass `--confirm-spec on`; a project can keep `on`
in `.tdd/confirm-spec`, and `--confirm-spec off` leaves it out for one run. If the JSON holds `confirm_spec`, do
section 6 right after every `spec_trace.py`, before phase `tests`.

## 2. locked and lean (role-split agents)

lean skips the two review steps (2b and 2h); everything else is the same.

a. **Design.** Phase `design`. Agent `tdd-pipeline:designer`: "Run folder: <run_dir>. Write the design."
   Then `state.py status`: if `01-design.md` has `status: blocked`, finish blocked with its reason. If
   `problems` lists a command that is not a shell command, send the designer back once: "Run folder:
   <run_dir>. <the problem>." Check `state.py status` again; still listed: finish blocked with it.

b. **Design review (locked).** Phase `design-review`. Agent `tdd-pipeline:design-reviewer`: "Run folder:
   <run_dir>. Review the design." Read the verdict in `02-design-review.md` with `state.py status`.
   - `approve`: go on.
   - `revise` or `unknown`: Agent `tdd-pipeline:designer`: "Run folder: <run_dir>. Revise the design for
     02-design-review.md." Then review again. After 2 revisions without approve, finish blocked.

c. **Spec trace.** `python3 "${CLAUDE_SKILL_DIR}/../../scripts/spec_trace.py"`. It writes `spec-trace.md` (tests to rewrite, criteria without
   tests). If it reports `reused` IDs, send the designer back once: "Run folder: <run_dir>. Criterion IDs
   were reused; see spec-trace.md." and run the trace again. With `confirm_spec`: section 6 now.

d. **Tests.** Phase `tests`. Agent `tdd-pipeline:test-writer`: "Run folder: <run_dir>. Write the tests."

e. **Red.** Phase `red`. `python3 "${CLAUDE_SKILL_DIR}/../../scripts/run_tests.py" red`.
   - `red: yes`: go on.
   - An `error` instead of `red`: it names the document and key. Send its author (designer for
     `01-design.md`, test-writer for `03-tests.md`) back once with the error, then check red again.
   - `no` (the new tests already pass) or `build-error` or `timeout`: Agent `tdd-pipeline:test-writer` once
     more: "Run folder: <run_dir>. The red check says red: <value>; fix the tests." Check red again. Still not
     `yes`: finish blocked.

f. **Lock.** `python3 "${CLAUDE_SKILL_DIR}/../../scripts/snapshot_tests.py" snapshot`. From here the tests cannot change.

g. **Implement.** Phase `implement`. Agent `tdd-pipeline:implementer`: "Run folder: <run_dir>. Implement the
   design." When it stops, a hook runs the tests and sends it back with the failures, up to 3 rounds. Then
   `state.py status`: if `05-test-result.md` is missing, run `python3 "${CLAUDE_SKILL_DIR}/../../scripts/run_tests.py" green` yourself. Not
   `status: pass`: finish blocked ("tests still fail after 3 rounds").

h. **Code review (locked).** `python3 "${CLAUDE_SKILL_DIR}/../../scripts/state.py" diff`, phase `review`. Agent `tdd-pipeline:code-reviewer`:
   "Run folder: <run_dir>. Review the change." Verdict in `06-code-review.md`:
   - `ready`: go on.
   - `unknown` (no front matter): ask once more, "Run folder: <run_dir>. End your review with the front
     matter block." Still `unknown`: go on and say so in the report.
   - `fix` or `rework`: phase `fix`. Agent `tdd-pipeline:implementer`: "Run folder: <run_dir>. Fix what
     06-code-review.md lists." The hook runs the tests again when it stops; read `05-test-result.md` with
     `state.py status`. Not `status: pass`: finish blocked. There is no second review.

i. **Finish.** `python3 "${CLAUDE_SKILL_DIR}/../../scripts/state.py" finish`.

## 3. single (default: one context, configuration 2)

No agents. You do each step yourself, in order, and the scripts and hooks still apply:

1. Phase `design`: read the code, update the spec criteria (format in `handoff.md`), write `01-design.md`.
2. `spec_trace.py` (with `confirm_spec`: section 6 now); phase `tests`: write the tests with `/* spec: ID */` comments and `03-tests.md` (keep `new_test_command` narrow so it builds and runs only the new tests, not unrelated checks).
3. Phase `red`: `run_tests.py red`. Not `yes`: fix the tests once, then finish blocked.
4. `snapshot_tests.py snapshot`; phase `implement`: change the source only. A hook refuses test edits.
5. `run_tests.py green`; on fail, read `05-test-result.md` and fix the source; at most 3 rounds.
6. `state.py finish`.

## 4. reviewed (single plus one independent review, configuration 6)

Steps 1 to 5 of single. When `run_tests.py green` passes (not before; if it still fails after 3 rounds, finish
blocked):

6. `state.py diff`, phase `review`. Agent `tdd-pipeline:final-reviewer`: "Run folder: <run_dir>. Review the
   change." Add nothing: the review is worth its cost only if the reviewer does not get your reasoning. Read
   `06-code-review.md`.
   - `ready`: go to 9.
   - `unknown` (no front matter): ask once more, "Run folder: <run_dir>. End your review with the front matter
     block." Still `unknown`: go to 9 and say so in the report.
   - `fix` or `rework`: check each finding against the code. Leave out one that is wrong and say why in
     `04-impl.md`; do 7 and 8 for the rest.
7. If a finding changes the spec and the run has `confirm_spec`: section 6 first. If a finding needs a test
   (missing, too narrow or wrong): phase `tests`, write or correct it and update `03-tests.md`; phase `red`,
   `run_tests.py red`. Here `red: no` is fine when only the test was missing. Then `snapshot_tests.py snapshot` to
   lock the tests again.
8. Phase `fix`: change the source only, then `run_tests.py green`; at most 2 rounds. There is no second review.
9. `state.py finish`.

### With a second reviewer

Two reviewers read the change without knowing of each other, and a third agent makes one list of the two. Do this
in place of the agent call in step 6, after `state.py diff` and phase `review`:

a. `python3 "${CLAUDE_SKILL_DIR}/../../scripts/second_review.py" start`. It returns at once; the other model
   works in the background.
b. Agent `tdd-pipeline:final-reviewer` with the sentence of step 6. This time its review is `06-review-1.md`; ask
   once more if its verdict is `unknown`.
c. `python3 "${CLAUDE_SKILL_DIR}/../../scripts/second_review.py" wait`. While it says `running`, run it again: a
   call waits 90 seconds, and the script stops the review itself at its time limit. Do nothing else meanwhile, above
   all no fixing from `06-review-1.md`: `state.py phase` refuses to leave the review until the two are one list.
   - `ok`: Agent `tdd-pipeline:review-merger`: "Run folder: <run_dir>. Merge the two reviews." If the verdict in
     `06-code-review.md` is `unknown`, ask once more; still `unknown`: `second_review.py alone --reason "the merge
     gave no list"`.
   - `failed`: `06-code-review.md` now holds Claude's review alone. Do not merge and do not start it again.
   - `error` here or in a: `second_review.py alone --reason "<the error>"`.

Then go on with the verdict in `06-code-review.md` as in step 6. A finding under `dropped:` needs nothing. Look at
one under `undecided:` in the code yourself; if you cannot settle it, leave the code as it is and name it in the
report.

## 5. subagent (common subagent setup, configuration 3)

This mode reproduces a common subagent setup for measurement: no test lock, no test script, and you may
brief each agent in your own words as you usually would. Steps: designer, design-reviewer (as in 2a and 2b),
then phase `tests` and Agent `tdd-pipeline:implementer` asked to write the tests, then phase `red` and Agent
`tdd-pipeline:test-checker` ("Run folder: <run_dir>. Run the new tests; they should fail."), then phase
`implement` and the implementer again to implement, then the test-checker; repeat implement and check up to
3 rounds. Then `state.py diff`, phase `review`, the code-reviewer as in 2h, and `state.py finish`.

## 6. Confirm the spec (only when `state.py start` printed `confirm_spec`)

`python3 "${CLAUDE_SKILL_DIR}/../../scripts/spec_confirm.py" show`. `not needed`: go on without a word. `needed`: the
spec now says something the user has not agreed to, and `state.py phase` refuses the next steps until they have.

a. Write to the user in their language: the lines in `changes` with every criterion sentence word for word, and for
   each criterion one sentence on what in the request led to it, or that you added it yourself. If `state.py start`
   printed `spec_waiting_from`, say that part of this was left open by an earlier run.
b. Ask with AskUserQuestion, one question that ends in `(spec <code>)` with the `code` from the JSON. Options, with
   descriptions in the user's language: `Confirm` (in Korean `확인`), `Change`, `Stop`. Keep the `Confirm` label as it
   is: a hook reads the answer and records it. Never answer for the user or record it another way.
   - Confirmed: go on; `state.py phase tests` now works.
   - `Change` or words of their own: if they did not say what to change, ask and end your turn. Then correct the spec
     and `01-design.md` (locked and lean: Agent `tdd-pipeline:designer`: "Run folder: <run_dir>. The user asks for
     this change to the spec: <their words>. Revise the spec and the design.", and in locked the design review
     again), run `spec_trace.py` and start again at `show`.
   - `Stop`: finish blocked with "the user stopped at the spec".
   - Nobody answered, or the question was closed: do not ask again and do not go on. Say that the run waits for their
     answer and end your turn. When they write again, start again at `show`.
c. No AskUserQuestion tool (an unattended run such as `claude -p`): finish blocked with "the spec change was not
   confirmed: nobody to ask", and put `changes` in the report.

A later change to the spec, also one after the review, waits in the same way and shows only what is new. After a stop
the changed spec stays in the project: say so, and offer to put the files back from `<run_dir>/spec-agreed/`.

## 7. Report

`state.py finish` prints one line that starts with `TDD RESULT`. Reply with that line exactly as printed, then
two or three sentences: what was wrong, which files changed (`changed_files` in `04-impl.md`), and anything the code review
left open. With a second reviewer, say whether both reviews came in; if `second_review=failed`, say that only Claude
reviewed the change, and why. If the run was blocked, say at which step and why, and what the user can decide.
