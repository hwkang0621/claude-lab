#!/usr/bin/env python3
"""Run state for the tdd-pipeline skill. Python 3 standard library only.

    state.py start --goal TEXT|- [--mode M] [--build CMD] [--test CMD] [--spec-dir DIR] [--second-reviewer MODEL|none]
                   [--confirm-spec on|off]
    state.py phase NAME
    state.py status            front matter of every hand-off document, as JSON (no bodies)
    state.py diff              write .tdd/<run>/diff.patch for the reviewer; after the review, write
                               diff-after-review.patch instead, so the reviewed state stays on record
    state.py finish [--blocked REASON]

Paths are relative to the project folder ($CLAUDE_PROJECT_DIR, else the current folder).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import second_review  # noqa: E402
import snapshot_tests  # noqa: E402
import spec_confirm  # noqa: E402
import tddlib  # noqa: E402

PHASES = ("design", "design-review", "tests", "red", "implement", "green", "review", "fix", "done", "blocked")
DOCS = ("00-task.md", "01-design.md", "02-design-review.md", "spec-trace.md", "03-tests.md", "04-impl.md",
        "05-test-result.md", "05-test-check.md", "05-test-check-red.md", "06-review-1.md", "06-review-2.md", "06-code-review.md")


def fail(msg, code=2):
    print(json.dumps({"error": msg}))
    sys.exit(code)


def need_run(root):
    run = tddlib.current_run(root)
    if run is None:
        fail("no tdd-pipeline run here; start one with state.py start")
    return run


def new_run_id(base):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_id, n = stamp, 1
    while os.path.exists(os.path.join(base, run_id)):
        n += 1
        run_id = "%s-%d" % (stamp, n)
    return run_id


def exclude_from_git(root):
    info = os.path.join(root, ".git", "info")
    if not os.path.isdir(info):
        return
    path = os.path.join(info, "exclude")
    try:
        with open(path, encoding="utf-8") as f:
            if any(l.strip() in (".tdd/", ".tdd", "/.tdd/") for l in f):
                return
    except OSError:
        pass
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n# tdd-pipeline run state\n.tdd/\n")
    except OSError:
        pass  # a sandbox may keep .git read-only; the diff leaves .tdd/ out by pathspec anyway


def read_setting(root, name, default=""):
    """The text of .tdd/NAME without spaces around it, or DEFAULT without that file."""
    try:
        with open(os.path.join(tddlib.tdd_root(root), name), encoding="utf-8-sig") as f:
            return f.read().strip()
    except OSError:
        return default
    except UnicodeDecodeError:
        fail(".tdd/%s is not UTF-8 text; save it as UTF-8 (`>` in Windows PowerShell 5.1 writes UTF-16)" % name)


def pick_second_reviewer(args, root, mode):
    """The opencode model named for this run or in .tdd/second-reviewer; None without one, or outside reviewed mode."""
    model = args.second_reviewer
    if model == "none":
        return None
    if model and mode != "reviewed":
        fail("--second-reviewer works in reviewed mode only")
    if not model and mode == "reviewed":
        model = read_setting(root, "second-reviewer")
    why = second_review.problem(model) if model else None
    if why:
        fail(why)
    return model or None


def pick_confirm_spec(args, root, mode):
    """Whether this run stops for the user when it changed the spec (--confirm-spec, else .tdd/confirm-spec)."""
    if mode == "subagent":
        if args.confirm_spec == "on":
            fail("--confirm-spec does not work in subagent mode")
        return False
    value = args.confirm_spec
    if not value:
        value = read_setting(root, "confirm-spec", "off")
    if value not in ("on", "off"):
        fail(".tdd/confirm-spec must be on or off, not %r" % value)
    return value == "on"


def pick_spec_dir(args, root):
    """The spec folder of this run. Not one that holds .tdd/: the run copies its spec there, into itself, and with the
    project folder as the spec every source file would be spec."""
    spec_path = os.path.join(root, args.spec_dir)
    spec = os.path.realpath(spec_path)
    state = os.path.realpath(tddlib.tdd_root(root))
    if state == spec or state.startswith(spec.rstrip(os.sep) + os.sep):
        fail("--spec-dir %s holds .tdd/ itself; name a folder with only the spec files, such as specs" % args.spec_dir)
    # The hooks compare it with paths written this way; a folder outside the project stays as given.
    return tddlib.rel_to_root(spec_path, root) or args.spec_dir


def pattern_problem(root, pattern):
    """Why PATTERN would match no file, or None. A pattern that never matches leaves the tests unlocked unseen."""
    if pattern.startswith(("/", "./", "../")):
        return "write it relative to the project folder, without / or ./ in front"
    if pattern.endswith("/") or os.path.isdir(os.path.join(root, pattern)):
        return "that is a folder; write %s/**" % pattern.rstrip("/")
    if pattern.endswith("/**") and any(c in pattern[:-3] for c in "*?["):
        return "the folder before /** takes no wildcard; test/** already matches a test folder at any depth"
    return None


def pick_test_patterns(root):
    """The patterns in .tdd/test-patterns, one per line; they replace the defaults. [] without any."""
    lines = [l.strip() for l in read_setting(root, "test-patterns").split("\n")]
    patterns = [l for l in lines if l and not l.startswith("#")]
    for pattern in patterns:
        why = pattern_problem(root, pattern)
        if why:
            fail(".tdd/test-patterns: %s: %s" % (pattern, why))
    return patterns


def refuse_unconfirmed(root, run):
    if spec_confirm.waiting(root, run):
        fail("the user has not confirmed the spec change yet; go on with spec_confirm.py show")


def cmd_start(args, root):
    goal = sys.stdin.read() if args.goal == "-" else args.goal
    goal = goal.strip()
    if not goal:
        fail("--goal is empty")
    mode = args.mode
    if not mode:
        mode = read_setting(root, "mode")
    mode = mode or tddlib.DEFAULT_MODE
    if mode not in tddlib.MODES:
        fail("unknown mode %r; use one of %s" % (mode, ", ".join(tddlib.MODES)))
    second = pick_second_reviewer(args, root, mode)
    confirm = pick_confirm_spec(args, root, mode)
    patterns = pick_test_patterns(root)
    spec_dir = pick_spec_dir(args, root)
    previous = tddlib.current_run(root)
    base = tddlib.tdd_root(root)
    os.makedirs(base, exist_ok=True)
    run_id = new_run_id(base)
    run = os.path.join(base, run_id)
    os.makedirs(os.path.join(run, "logs"))
    front = {"goal": goal.splitlines()[0][:200], "mode": mode, "spec_dir": spec_dir}
    if args.build:
        front["build_command"] = args.build
    if args.test:
        front["test_command"] = args.test
    if patterns:
        front["test_patterns"] = patterns
    if second:
        front["second_reviewer"] = second
    if confirm:
        front["confirm_spec"] = True
    body = "## Request\n\n" + goal + "\n"
    tddlib.write_doc(os.path.join(run, "00-task.md"), front, body)
    spec_src = os.path.join(root, spec_dir)
    if os.path.isdir(spec_src):
        shutil.copytree(spec_src, os.path.join(run, "spec-base"))
    else:
        os.makedirs(os.path.join(run, "spec-base"))
    left_open = spec_confirm.begin(root, run, previous) if confirm else None
    tddlib.write_phase(run, "design")
    with open(os.path.join(base, "current"), "w", encoding="utf-8") as f:
        f.write(run_id + "\n")
    exclude_from_git(root)
    out = {"run_dir": tddlib.rel_to_root(run, root), "run_id": run_id, "mode": mode}
    if patterns:
        out["test_patterns"] = patterns
    if second:
        out["second_reviewer"] = second
    if confirm:
        out["confirm_spec"] = True
    if left_open:
        out["spec_waiting_from"] = left_open
    print(json.dumps(out))


def cmd_phase(args, root):
    run = need_run(root)
    if args.name not in PHASES:
        fail("unknown phase %r; use one of %s" % (args.name, ", ".join(PHASES)))
    if (args.name in ("tests", "red", "implement", "fix") and tddlib.read_phase(run) == "review"
            and tddlib.second_reviewer(run) and not os.path.exists(os.path.join(run, "06-code-review.md"))):
        fail("06-code-review.md is not there yet: the two reviews must be one list before anything changes; "
             "go on with second_review.py wait")
    if args.name not in ("design", "design-review", "blocked"):
        refuse_unconfirmed(root, run)
    tddlib.write_phase(run, args.name)
    print(json.dumps({"phase": args.name}))


def cmd_status(args, root):
    run = need_run(root)
    docs = {}
    for name in DOCS:
        path = os.path.join(run, name)
        if os.path.exists(path):
            docs[name] = tddlib.read_doc(path)
    out = {"run_dir": tddlib.rel_to_root(run, root), "phase": tddlib.read_phase(run),
           "mode": tddlib.run_mode(run), "counters": tddlib.load_counters(run), "docs": docs,
           "problems": command_problems(docs)}
    confirm = spec_confirm.state(root, run)
    if confirm:
        out["spec_confirm"] = confirm
    print(json.dumps(out, ensure_ascii=False))


COMMAND_KEYS = (("01-design.md", "build_command"), ("01-design.md", "test_command"),
                ("03-tests.md", "new_test_command"))


def command_problems(docs):
    """Commands in the hand-off documents that a shell could not run as written."""
    out = []
    for name, key in COMMAND_KEYS:
        value = docs.get(name, {}).get(key)
        why = tddlib.command_problem(value) if isinstance(value, str) else None
        if why:
            out.append("%s %s is not a shell command: %s" % (name, key, why))
    return out


def git_out(root, *args):
    r = subprocess.run(["git"] + list(args), cwd=root, capture_output=True, text=True)
    if r.returncode not in (0, 1):
        raise RuntimeError(r.stderr.strip() or "git failed")
    return r.stdout


def cmd_diff(args, root):
    run = need_run(root)
    if shutil.which("git") is None or not os.path.isdir(os.path.join(root, ".git")):
        fail("diff needs a git work tree")
    exclude = ":(exclude)" + tddlib.TDD_DIR
    try:
        patch = git_out(root, "diff", "--no-color", "HEAD", "--", ".", exclude)
        others = [f for f in git_out(root, "ls-files", "-z", "--others", "--exclude-standard", "--", ".",
                                      exclude).split("\0") if f]
        # Built objects and binaries that are not ignored by git are left out; the reviewer needs source only.
        others = [rel for rel in others if not snapshot_tests.is_build_output(os.path.join(root, rel))]
        for rel in others:
            patch += git_out(root, "diff", "--no-color", "--no-index", "--", "/dev/null", rel)
    except (RuntimeError, OSError) as e:
        fail(str(e))
    reviewed = os.path.exists(os.path.join(run, "06-code-review.md"))
    path = os.path.join(run, "diff-after-review.patch" if reviewed else "diff.patch")
    with open(path, "w", encoding="utf-8") as f:
        f.write(patch)
    print(json.dumps({"diff": tddlib.rel_to_root(path, root),
                      "lines": patch.count("\n"), "new_files": len(others)}))


def report_line(root, run):
    tests = tddlib.read_doc(os.path.join(run, "03-tests.md"))
    result = tddlib.read_doc(os.path.join(run, "05-test-result.md"))
    check = tddlib.read_doc(os.path.join(run, "05-test-check.md"))
    review = tddlib.read_doc(os.path.join(run, "06-code-review.md"))
    counters = tddlib.load_counters(run)
    phase = tddlib.read_phase(run)
    status = result.get("status") or check.get("status") or "unknown"
    if phase == "blocked":
        status = "blocked"
    line = ("TDD RESULT status=%s red=%s rounds=%s blocked_test_edits=%s restored_test_files=%s review=%s mode=%s"
            % (status, tests.get("red") or "n/a", result.get("round") or counters.get("green_rounds", 0),
               counters.get("blocked_test_edits", 0), counters.get("restored_test_files", 0),
               review.get("verdict") or "n/a", tddlib.run_mode(run)))
    if tddlib.second_reviewer(run):
        second = "n/a" if not review else "failed" if review.get("second_review") else "ok"
        line += " second_review=" + second
    confirm = spec_confirm.state(root, run)
    if confirm:
        line += " spec_confirm=" + confirm
    return line


def cmd_finish(args, root):
    run = need_run(root)
    if args.blocked:
        if spec_confirm.waiting(root, run):
            tddlib.bump(run, spec_confirm.LEFT_OPEN)
        tddlib.write_phase(run, "blocked")
        with open(os.path.join(run, "blocked.md"), "w", encoding="utf-8") as f:
            f.write(args.blocked.strip() + "\n")
    else:
        refuse_unconfirmed(root, run)
        tddlib.write_phase(run, "done")
    print(report_line(root, run))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", help="project folder (default: $CLAUDE_PROJECT_DIR or the current folder)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--goal", required=True, help="the request, or - to read it from stdin")
    s.add_argument("--mode")
    s.add_argument("--build")
    s.add_argument("--test")
    s.add_argument("--spec-dir", default="specs")
    s.add_argument("--second-reviewer", metavar="MODEL", help="opencode model that also reviews, or none")
    s.add_argument("--confirm-spec", choices=("on", "off"), help="stop for the user when the run changed the spec")
    s = sub.add_parser("phase")
    s.add_argument("name")
    sub.add_parser("status")
    sub.add_parser("diff")
    s = sub.add_parser("finish")
    s.add_argument("--blocked", help="stop the run as blocked, with this reason")
    args = p.parse_args(argv)
    root = tddlib.project_dir(root=args.root)
    {"start": cmd_start, "phase": cmd_phase, "status": cmd_status, "diff": cmd_diff, "finish": cmd_finish}[args.cmd](
        args, root)


if __name__ == "__main__":
    main()
