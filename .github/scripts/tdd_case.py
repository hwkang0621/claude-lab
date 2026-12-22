#!/usr/bin/env python3
"""Cases for running the tdd-pipeline with `claude -p` (SPEC-004 stage 3).

A case is a folder under plugins/tdd-pipeline/cases/<case>/ with:
  case.json      where the work folder comes from and how to build and run the hidden test
  prompt.md      the task, the same text for every configuration
  hidden/        the hidden test; never copied into the work folder
  workdir-add/   files added to the work folder (specs, old tests), committed before the run
  fix.patch      self-written cases only: the fix, used by `verify`

case.json takes either "scaffold" (a script under the repository root that builds the work folder) or
"repo", "parent" and "fix" (a public GitHub repository and two commit hashes). "hidden" has "build" and
"run" shell commands, run from the top of a copy of the work folder with the hidden files in .hidden/.

Commands:
  prepare CASE_DIR WORK_DIR [--ref parent|fix]   build the work folder (default: the parent commit)
  rebuild CASE_DIR PATCH WORK_DIR                a fresh work folder with a run's diff.patch applied: the state
                                                 the reviewer saw, for scoring the run before its review
  hidden CASE_DIR WORK_DIR                       copy WORK_DIR without .git and .tdd, add the hidden
                                                 test, build and run it; prints "HIDDEN status=..."
  verify CASE_DIR                                no Claude: the hidden test must fail on the parent
                                                 and pass on the fix
  changes BASE_DIR WORK_DIR [--diff FILE]        what the run changed: files tracked in BASE_DIR (a fresh
                                                 `prepare` of the same case) compared with WORK_DIR, plus
                                                 new files not ignored there; git runs only in BASE_DIR
  report STREAM_JSONL                            summary of a `claude -p --output-format stream-json`
                                                 run: the TDD RESULT line, cost, turns, tokens, agents

Exit codes of hidden: 0 pass, 1 fail, 2 build-error, 3 timeout. Standard library only; run with
`python3 -I`.
"""
import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHA = re.compile(r"^[0-9a-f]{40}$")
REPO = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
IDENT = ["-c", "user.name=tdd-case", "-c", "user.email=tdd-case@example.invalid", "-c", "commit.gpgsign=false"]
HIDDEN_CODES = {"pass": 0, "fail": 1, "build-error": 2, "timeout": 3}
TAIL_LINES = 40


class CaseError(Exception):
    pass


def load_case(case_dir):
    path = os.path.join(case_dir, "case.json")
    try:
        with open(path, encoding="utf-8") as f:
            case = json.load(f)
    except (OSError, ValueError) as e:
        raise CaseError("cannot read %s: %s" % (path, e))
    if not isinstance(case, dict):
        raise CaseError("case.json must be an object")
    hidden = case.get("hidden")
    if not isinstance(hidden, dict) or not all(isinstance(hidden.get(k), str) and hidden[k] for k in ("build", "run")):
        raise CaseError("case.json needs hidden.build and hidden.run")
    if "scaffold" in case:
        rel = case["scaffold"]
        if not isinstance(rel, str) or rel.startswith("/") or ".." in rel.split("/"):
            raise CaseError("scaffold must be a path under the repository")
        if not os.path.isfile(os.path.join(ROOT, rel)):
            raise CaseError("scaffold not found: %s" % rel)
        patch = case.get("fix_patch")
        if not isinstance(patch, str) or "/" in patch or not os.path.isfile(os.path.join(case_dir, patch)):
            raise CaseError("a scaffold case needs fix_patch, a file in the case folder")
    else:
        if not isinstance(case.get("repo"), str) or not REPO.match(case["repo"]):
            raise CaseError("repo must be https://github.com/<owner>/<name>")
        for k in ("parent", "fix"):
            if not isinstance(case.get(k), str) or not SHA.match(case[k]):
                raise CaseError("%s must be a full commit hash" % k)
    if not os.path.isdir(os.path.join(case_dir, "hidden")):
        raise CaseError("hidden/ is missing")
    if not os.path.isfile(os.path.join(case_dir, "prompt.md")):
        raise CaseError("prompt.md is missing")
    return case


def git(work, *args, check=True):
    r = subprocess.run(["git"] + IDENT + list(args), cwd=work, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise CaseError("git %s failed: %s" % (" ".join(args), (r.stderr or r.stdout).strip()))
    return r


def prepare(case_dir, work, ref="parent"):
    case = load_case(case_dir)
    if os.path.exists(work) and os.listdir(work):
        raise CaseError("work folder is not empty: %s" % work)
    os.makedirs(work, exist_ok=True)
    if "scaffold" in case:
        r = subprocess.run(["bash", os.path.join(ROOT, case["scaffold"])], cwd=work, capture_output=True, text=True)
        if r.returncode != 0:
            raise CaseError("scaffold failed: %s" % (r.stderr or r.stdout).strip())
        if ref == "fix":
            git(work, "apply", os.path.join(os.path.abspath(case_dir), case["fix_patch"]))
            git(work, "commit", "-q", "-am", "fix")
    else:
        git(work, "init", "-q")
        # One commit only, so the answer (the fix and what follows it) is not in the work folder.
        git(work, "fetch", "-q", "--depth", "1", case["repo"], case[ref])
        git(work, "checkout", "-q", "--detach", "FETCH_HEAD")
    add = os.path.join(case_dir, "workdir-add")
    if os.path.isdir(add):
        shutil.copytree(add, work, dirs_exist_ok=True)
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "case files: specs and tests for the task")
    return case


def rebuild(case_dir, patch, work):
    """The parent with PATCH applied. git apply refuses paths outside WORK."""
    prepare(case_dir, work)
    path = os.path.abspath(patch)
    if os.path.islink(path) or not os.path.isfile(path):
        raise CaseError("no patch file: %s" % patch)
    if os.path.getsize(path):
        git(work, "apply", "--whitespace=nowarn", path)
        # Committed, so `changes` against this folder shows only what came after the patch.
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "state before the review")


def ignore_top(src_root):
    def ignore(path, names):
        if os.path.abspath(path) == src_root:
            return [n for n in names if n in (".git", ".tdd", ".hidden")]
        return []
    return ignore


def tail(text, n=TAIL_LINES):
    lines = text.splitlines()
    return "\n".join(lines[-n:])


def hidden(case_dir, work, timeout=1200, keep=None):
    """Build and run the hidden test on a copy of WORK. Returns (status, output tail)."""
    case = load_case(case_dir)
    base = keep or tempfile.mkdtemp(prefix="tdd-hidden-")
    src = os.path.join(base, "src")
    if os.path.exists(src):
        shutil.rmtree(src)
    root = os.path.abspath(work)
    # The work folder was written by an agent: copy it without .git (whose config could run programs)
    # and without the run's own .tdd/, and never follow links out of it.
    shutil.copytree(root, src, symlinks=True, ignore=ignore_top(root))
    shutil.copytree(os.path.join(case_dir, "hidden"), os.path.join(src, ".hidden"))
    env = dict(os.environ)
    for k in list(env):
        if "TOKEN" in k or "SECRET" in k:
            del env[k]
    out = ""
    for step in ("build", "run"):
        try:
            r = subprocess.run(["bash", "-c", case["hidden"][step]], cwd=src, env=env, capture_output=True,
                               text=True, timeout=timeout, errors="replace")
        except subprocess.TimeoutExpired:
            return "timeout", out + "\n[%s timed out after %ss]" % (step, timeout)
        out += "$ %s\n%s%s" % (case["hidden"][step], r.stdout, r.stderr)
        if r.returncode != 0:
            return ("build-error" if step == "build" else "fail"), tail(out)
    return "pass", tail(out)


def verify(case_dir):
    """No Claude: the hidden test fails on the parent and passes on the fix."""
    name = os.path.basename(os.path.abspath(case_dir))
    results = {}
    for ref in ("parent", "fix"):
        tmp = tempfile.mkdtemp(prefix="tdd-verify-")
        try:
            work = os.path.join(tmp, "work")
            prepare(case_dir, work, ref)
            status, out = hidden(case_dir, work, keep=os.path.join(tmp, "hidden"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        results[ref] = status
        print("== %s on %s: %s\n%s" % (name, ref, status, out))
    ok = results["parent"] == "fail" and results["fix"] == "pass"
    print("VERIFY case=%s parent=%s fix=%s %s" % (name, results["parent"], results["fix"], "ok" if ok else "BAD"))
    return ok


def read_file(path):
    """Bytes of a regular file, or None for a missing file, a link or anything else."""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if not os.path.isfile(path) or os.path.islink(path) or st.st_size > 5 * 1024 * 1024:
        return None if not os.path.lexists(path) else b"\0(not a regular file, or over 5 MB)"
    with open(path, "rb") as f:
        return f.read()


def text_lines(data):
    if data is None:
        return []
    if b"\0" in data:
        return None
    return data.decode("utf-8", errors="replace").splitlines(keepends=True)


def changes(base, work):
    """Compare WORK with BASE. Returns ([(kind, path)], unified diff text). kind is M, D or A."""
    tracked = [p for p in git(base, "ls-files", "-z").stdout.split("\0") if p]
    tracked_set = set(tracked)
    found, diff = [], []

    def add(kind, rel, old, new):
        found.append((kind, rel))
        a, b = text_lines(old), text_lines(new)
        if a is None or b is None:
            diff.append("Binary files a/%s and b/%s differ\n" % (rel, rel))
            return
        diff.extend(difflib.unified_diff(a, b, "a/" + rel if old is not None else "/dev/null",
                                         "b/" + rel if new is not None else "/dev/null"))
        if diff and not diff[-1].endswith("\n"):
            diff[-1] += "\n"

    for rel in tracked:
        old = read_file(os.path.join(base, rel))
        new = read_file(os.path.join(work, rel))
        if new is None and not os.path.lexists(os.path.join(work, rel)):
            add("D", rel, old, None)
        elif old != new:
            add("M", rel, old, new)
    new_files = []
    root = os.path.abspath(work)
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath == root:
            dirnames[:] = [d for d in dirnames if d not in (".git", ".tdd")]
        for name in filenames:
            rel = os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/")
            if rel not in tracked_set:
                new_files.append(rel)
    if new_files:
        r = subprocess.run(["git", "check-ignore", "--no-index", "--stdin", "-z"], cwd=base,
                           input="\0".join(new_files) + "\0", capture_output=True, text=True)
        ignored = set(p for p in r.stdout.split("\0") if p)
        for rel in sorted(new_files):
            if rel not in ignored:
                add("A", rel, None, read_file(os.path.join(work, rel)))
    return found, "".join(diff)


def read_stream(path):
    events = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if isinstance(ev, dict):
                events.append(ev)
    return events


def summarize(events):
    # A run that waits for a background agent ends its turn and starts another, so there can be several
    # result events. Cost and tokens in the last one cover the whole run; turns and time do not, so add those.
    result = None
    turns = duration = 0
    agents = []
    for ev in events:
        if ev.get("type") == "result":
            result = ev
            turns += int(ev.get("num_turns") or 0)
            duration += float(ev.get("duration_ms") or 0)
        if ev.get("type") == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in ("Agent", "Task"):
                    agents.append(str((block.get("input") or {}).get("subagent_type", "?")))
    s = {"agents": agents, "found_result": result is not None}
    if result is None:
        return s
    text = result.get("result") if isinstance(result.get("result"), str) else ""
    m = re.findall(r"TDD RESULT [^\n`]*", text)
    s["tdd_result"] = m[-1].strip() if m else ""
    s["subtype"] = result.get("subtype", "")
    s["is_error"] = bool(result.get("is_error"))
    s["cost_usd"] = float(result.get("total_cost_usd") or 0)
    s["turns"] = turns
    s["duration_s"] = round(duration / 1000)
    s["permission_denials"] = len(result.get("permission_denials") or [])
    tokens = {}
    for model, u in (result.get("modelUsage") or {}).items():
        if not isinstance(u, dict):
            continue
        tokens[model] = {
            "in": int(u.get("inputTokens") or 0),
            "out": int(u.get("outputTokens") or 0),
            "cache_read": int(u.get("cacheReadInputTokens") or 0),
            "cache_write": int(u.get("cacheCreationInputTokens") or 0),
            "cost_usd": float(u.get("costUSD") or u.get("costUsd") or 0),
        }
    s["tokens"] = tokens
    return s


def tdd_fields(line):
    return dict(kv.split("=", 1) for kv in line.split()[2:] if "=" in kv)


def report_md(s, case="", config=""):
    rows = [("case", case), ("config", config)]
    if not s["found_result"]:
        rows.append(("result", "no result event (the run stopped before it finished)"))
    else:
        rows += [
            ("TDD RESULT", s["tdd_result"] or "(none)"),
            ("end", "%s%s" % (s["subtype"], ", error" if s["is_error"] else "")),
            ("cost", "$%.2f" % s["cost_usd"]),
            ("turns", str(s["turns"])),
            ("time", "%ds" % s["duration_s"]),
            ("refused tool calls", str(s["permission_denials"])),
        ]
        for model, t in sorted(s["tokens"].items()):
            rows.append(("tokens " + model, "in %d, out %d, cache read %d, cache write %d, $%.2f"
                         % (t["in"], t["out"], t["cache_read"], t["cache_write"], t["cost_usd"])))
    rows.append(("agents called", ", ".join(s["agents"]) or "none"))
    out = ["| | |", "|---|---|"] + ["| %s | %s |" % (k, str(v).replace("|", "\\|")) for k, v in rows if v != ""]
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prepare")
    a.add_argument("case_dir")
    a.add_argument("work_dir")
    a.add_argument("--ref", choices=("parent", "fix"), default="parent")
    a = sub.add_parser("rebuild")
    a.add_argument("case_dir")
    a.add_argument("patch")
    a.add_argument("work_dir")
    a = sub.add_parser("hidden")
    a.add_argument("case_dir")
    a.add_argument("work_dir")
    a.add_argument("--timeout", type=int, default=1200)
    a = sub.add_parser("verify")
    a.add_argument("case_dir")
    a = sub.add_parser("changes")
    a.add_argument("base_dir")
    a.add_argument("work_dir")
    a.add_argument("--diff", help="write the unified diff here")
    a = sub.add_parser("report")
    a.add_argument("stream")
    a.add_argument("--case", default="")
    a.add_argument("--config", default="")
    a.add_argument("--json", action="store_true", help="print the summary as JSON instead of Markdown")
    args = p.parse_args(argv)
    try:
        if args.cmd == "prepare":
            prepare(args.case_dir, args.work_dir, args.ref)
            print("prepared %s (%s) in %s" % (os.path.basename(os.path.abspath(args.case_dir)), args.ref, args.work_dir))
            return 0
        if args.cmd == "rebuild":
            rebuild(args.case_dir, args.patch, args.work_dir)
            print("rebuilt %s in %s" % (args.patch, args.work_dir))
            return 0
        if args.cmd == "hidden":
            status, out = hidden(args.case_dir, args.work_dir, args.timeout)
            print(out)
            print("HIDDEN status=%s" % status)
            return HIDDEN_CODES[status]
        if args.cmd == "verify":
            return 0 if verify(args.case_dir) else 1
        if args.cmd == "changes":
            found, diff = changes(args.base_dir, args.work_dir)
            if args.diff:
                with open(args.diff, "w", encoding="utf-8") as f:
                    f.write(diff)
            for kind, rel in found:
                print("CHANGED %s %s" % (kind, rel))
            print("CHANGED files=%d" % len(found))
            return 0
        s = summarize(read_stream(args.stream))
        print(json.dumps(s, indent=2, sort_keys=True) if args.json else report_md(s, args.case, args.config))
        return 0
    except CaseError as e:
        print("error: %s" % e, file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
