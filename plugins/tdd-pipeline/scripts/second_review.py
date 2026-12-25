#!/usr/bin/env python3
"""A second final review by another model, through opencode. Python 3 standard library only.

    second_review.py start             begin the review in the background and return at once
    second_review.py wait [--for S]    ok | failed | running (after S seconds, default 90: call it again)
    second_review.py alone --reason R  go on with Claude's review alone, and say why in 06-code-review.md

The model is `second_reviewer` in 00-task.md (state.py start --second-reviewer, or .tdd/second-reviewer). It gets
the words of agents/final-reviewer.md and a copy of the project outside the work tree: tracked files and new files
git does not ignore, plus the request and the diff, and nothing else from .tdd/. opencode may only read, grep and
glob in that copy. Its review is saved as 06-review-2.md, Claude's is 06-review-1.md, and the review-merger agent
makes 06-code-review.md of the two.

A review that did not come is never read as "nothing found": `wait` then answers failed with the reason, and
06-code-review.md is Claude's review with `second_review: failed: ...` on top. The time limit is 900 seconds;
TDD_SECOND_REVIEW_TIMEOUT changes it.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tddlib  # noqa: E402

STATE = "second-review.json"
CLAUDES, OTHERS, MERGED = "06-review-1.md", "06-review-2.md", "06-code-review.md"
DEFAULT_TIMEOUT = 900
READ_TOOLS = ("read", "grep", "glob")
REVIEWER_MD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents", "final-reviewer.md")
MODEL = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.:@/-]+")


def problem(model):
    """Why MODEL cannot review here, or None. Checked when the run starts, not after all the work is done."""
    if not MODEL.fullmatch(model):
        return "the second reviewer must be an opencode model as provider/model, not %r" % model
    if os.name != "posix":
        return "the second reviewer works on Linux and macOS only"
    if shutil.which("opencode") is None:
        return "the second reviewer needs opencode on PATH"
    try:
        r = subprocess.run(["opencode", "--version"], capture_output=True, text=True, timeout=60)
        found = re.search(r"(\d+)\.\d+", r.stdout)
    except (OSError, subprocess.TimeoutExpired):
        found = None
    # Version 1 has other names for agents and permissions and would run without the read-only rules.
    if not found or int(found.group(1)) != 2:
        return "the second reviewer needs opencode 2; found %s" % (found.group(0) if found else "no version")
    return None


def config():
    """Deny everything, then open the three read tools inside the copy. The last matching rule wins."""
    rules = [{"action": "*", "resource": "*", "effect": "deny"}]
    rules += [{"action": a, "resource": "*", "effect": "allow"} for a in READ_TOOLS]
    rules.append({"action": "external_directory", "resource": "*", "effect": "deny"})
    return {"share": "disabled", "agents": {"reviewer": {
        "mode": "primary", "description": "Reads the project and nothing else.", "permissions": rules}}}


def copy_project(root, run, dest):
    r = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ".",
                        ":(exclude)" + tddlib.TDD_DIR], cwd=root, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "git failed")
    for rel in sorted(set(r.stdout.split("\0")) - {""}):
        src, to = os.path.join(root, rel), os.path.join(dest, rel)
        if os.path.islink(src) or os.path.isfile(src):  # not a deleted file or a submodule
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(src, to, follow_symlinks=False)
    docs = os.path.join(dest, tddlib.rel_to_root(run, root))
    os.makedirs(docs)
    for name in ("00-task.md", "diff.patch"):
        shutil.copyfile(os.path.join(run, name), os.path.join(docs, name))


def prompt(docs):
    with open(REVIEWER_MD, encoding="utf-8") as f:
        body = tddlib.split_front_matter(f.read())[1]
    return "%s\n\nThe run folder is `%s`.\n" % (body.strip(), docs)


def read_events(text):
    """(last message, error or None) from the JSON lines of `opencode run --format json`."""
    texts, last, error = {}, None, None
    for line in text.splitlines():
        try:
            ev = json.loads(line) if line.startswith("{") else None
        except ValueError:
            ev = None
        if not isinstance(ev, dict):
            continue
        part = ev.get("part") if isinstance(ev.get("part"), dict) else {}
        kind = ev.get("type")
        if kind == "step_start":
            last = part.get("messageID")
        elif kind == "text":
            texts.setdefault(part.get("messageID"), []).append(str(part.get("text", "")))
        elif kind == "tool_use":
            if (part.get("state") or {}).get("status") == "completed" and part.get("tool") not in READ_TOOLS:
                error = "it used a tool it may not use: %s" % part.get("tool")
        elif kind == "error" and not error:
            error = str((ev.get("error") or {}).get("message") or "opencode reported an error")
    return "".join(texts.get(last, [])), error


def review(root, run, limit):
    """Run the review. Returns None when 06-review-2.md holds one, else the reason."""
    model = str(tddlib.read_doc(os.path.join(run, "00-task.md")).get("second_reviewer") or "")
    tmp = tempfile.mkdtemp(prefix="tdd-second-review-")
    try:
        code = os.path.join(tmp, "code")
        os.makedirs(code)
        copy_project(root, run, code)
        env = dict(os.environ, OPENCODE_CONFIG_CONTENT=json.dumps(config()), OPENCODE_DISABLE_PROJECT_CONFIG="1",
                   OPENCODE_DISABLE_CLAUDE_CODE="1", OPENCODE_DISABLE_AUTOUPDATE="1")
        argv = ["opencode", "run", "--standalone", "--format", "json", "--agent", "reviewer", "--model", model,
                "--title", "review"]
        p = subprocess.Popen(argv, cwd=code, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        try:
            out, err = p.communicate(prompt(tddlib.rel_to_root(run, root)), timeout=limit)
        except subprocess.TimeoutExpired:
            return "it did not finish in %d s" % limit
        with open(os.path.join(run, "logs", "second-review.log"), "w", encoding="utf-8") as f:
            f.write(out + "\n--- stderr\n" + err)
        text, error = read_events(out)
        if text.strip():
            tddlib.write_review(os.path.join(run, OTHERS), "verdict", text)
        if error:
            return error
        if p.returncode != 0:
            return "opencode ended with exit code %d" % p.returncode
        if tddlib.read_doc(os.path.join(run, OTHERS)).get("verdict") not in ("ready", "fix", "rework"):
            return "its answer has no verdict"
        return None
    except (OSError, RuntimeError) as e:
        return str(e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- state between the calls

def load(run):
    try:
        with open(os.path.join(run, STATE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(run, **state):
    path = os.path.join(run, STATE)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(path + ".tmp", path)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def fail(msg):
    print(json.dumps({"error": msg}, ensure_ascii=False))
    return 2


def alone(run, reason):
    """Make Claude's review the result. False when there is none yet."""
    path = os.path.join(run, CLAUDES)
    if not os.path.exists(path):
        return False
    shutil.copyfile(path, os.path.join(run, MERGED))
    tddlib.set_front_matter_key(os.path.join(run, MERGED), "second_review", "failed: " + " ".join(reason.split())[:300])
    return True


def cmd_start(root, run):
    if not tddlib.second_reviewer(run):
        return fail("this run has no second reviewer")
    if not os.path.exists(os.path.join(run, "diff.patch")):
        return fail("run state.py diff first")
    limit = int(os.environ.get("TDD_SECOND_REVIEW_TIMEOUT", DEFAULT_TIMEOUT))
    for name in (STATE, OTHERS):
        if os.path.exists(os.path.join(run, name)):
            os.remove(os.path.join(run, name))
    save(run, status="running", pid=None, started=time.time(), limit=limit)
    # A session of its own, so that it outlives the shell command that started it. It writes the state from here on.
    subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--root", root, "work", str(limit)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    print(json.dumps({"status": "running"}))
    return 0


def cmd_work(root, run, limit):
    began = time.time()
    save(run, status="running", pid=os.getpid(), started=began, limit=limit)
    try:
        error = review(root, run, limit)
    except Exception as e:  # whatever it is, `wait` must hear of it
        error = "%s: %s" % (type(e).__name__, e)
    save(run, status="failed" if error else "ok", error=error, seconds=round(time.time() - began))
    os.killpg(0, signal.SIGKILL)  # opencode's children too, after a timeout


def cmd_wait(run, seconds):
    until = time.time() + seconds
    while True:
        state = load(run)
        if not state:
            return fail("no second review was started")
        if state["status"] == "running" and state["pid"] and not alive(state["pid"]):
            state = load(run)  # it may have ended between the two looks
            if state["status"] == "running":
                state = {"status": "failed", "error": "it stopped without a result"}
        elif state["status"] == "running" and time.time() > state["started"] + state["limit"] + 60:
            state = {"status": "failed", "error": "it did not finish in %d s" % state["limit"]}
        if state["status"] != "running" or time.time() >= until:
            break
        time.sleep(0.5)
    if state["status"] == "failed" and not alone(run, state["error"]):
        return fail("the second review failed (%s) and there is no %s yet; run the final-reviewer, then this again"
                    % (state["error"], CLAUDES))
    print(json.dumps({k: state[k] for k in ("status", "error", "seconds") if state.get(k) is not None},
                     ensure_ascii=False))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", help="project folder (default: $CLAUDE_PROJECT_DIR or the current folder)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start")
    s = sub.add_parser("wait")
    s.add_argument("--for", dest="seconds", type=float, default=90)
    s = sub.add_parser("alone")
    s.add_argument("--reason", required=True)
    s = sub.add_parser("work")
    s.add_argument("limit", type=int)
    args = p.parse_args(argv)
    root = tddlib.project_dir(root=args.root)
    run = tddlib.current_run(root)
    if run is None:
        return fail("no tdd-pipeline run here; start one with state.py start")
    if args.cmd == "start":
        return cmd_start(root, run)
    if args.cmd == "work":
        return cmd_work(root, run, args.limit)
    if args.cmd == "wait":
        return cmd_wait(run, args.seconds)
    if not alone(run, args.reason):
        return fail("there is no %s" % CLAUDES)
    print(json.dumps({"status": "alone"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
