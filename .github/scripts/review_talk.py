#!/usr/bin/env python3
"""Review-talk experiment (SPEC-006): does a reviewer on another model, or one that can ask back, find more?

  material RUNS_DIR --out DIR   RUNS_DIR/<run id>/ holds the unpacked artifact of each run in RUNS. Copy what the
                                experiment may show an agent to DIR/<case>-<run id>/, score every diff.patch
                                again with the case's hidden test, and write DIR/material.json.
                                Prints one "MATERIAL ..." line per run; exit 1 if any run is not as expected.
  review MATERIAL --by claude|other --out DIR   one one-way review of MATERIAL (one folder of `material`)
  talk REVIEW_DIR --tmp DIR     go on from an `other` review: the reviewer may ask the author back, twice at most.
                                Needs the same --tmp as the review, where the reviewer's session and folder are
  stage wrong|right MATERIALS --out DIR --cap USD   both reviews and the talk, twice for each diff
  probe --out DIR --cap USD     does opencode run here signed out, continue a session and stay read-only; then one
                                small review and talk on the self-written case, to learn the price
  combine MATERIALS REVIEWS --out DIR   make one list of two finished reviews, by Claude alone (merge) and after an
                                exchange with the other model (both). REVIEWS/<wrong|wrong-high|right>/ hold artifacts
  combine-summary DIR REVIEWS   the two against the reviews left apart, and what SPEC-006 decides
  blind DIR                     DIR/blind/: every finished review under a random number, without model names,
                                and an empty grades.csv
  summary DIR                   cost, tokens and time; with grades.csv filled in, the row of SPEC-006's table

The script carries the words between the agents and counts; it never edits or shortens them. The only thing it
adds is a mark on answers that show no evidence.

The unpacked files were written by an agent: they are read as plain files, links are refused, and the hidden
test runs without tokens in its environment (tdd_case.hidden). Standard library only; run with `python3 -I`.
"""
import argparse
import copy as copies
import csv
import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tdd_case  # noqa: E402

CASES = os.path.join(tdd_case.ROOT, "plugins", "tdd-pipeline", "cases")

# SPEC-006 "재료": the eight reviewed runs of SPEC-004's third measurement, and what the hidden test says about
# the state just before the review.
RUNS = {
    "50967046519": ("iproute2-flush-large-route", "fail"),
    "50969297094": ("iproute2-flush-large-route", "fail"),
    "50967640720": ("iproute2-unpadded-last-message", "fail"),
    "50969665487": ("iproute2-unpadded-last-message", "fail"),
    "50968108510": ("libnl-tunnel-link-refs", "pass"),
    "50970080175": ("libnl-tunnel-link-refs", "pass"),
    "50968793823": ("libnl-route-nhid-replace", "pass"),
    "50970697634": ("libnl-route-nhid-replace", "pass"),
}

# What an agent may see. Everything else in .tdd/ can hold the old review's findings or the fixes made after it.
KEEP = ("00-task.md", "01-design.md", "diff.patch")
# 01-design.md is written before the review, but nothing stops a later edit; lines like these need a look.
REVIEW_WORDS = re.compile(r"06-code-review|final-reviewer|after (?:the )?review|review finding", re.I)
MAX_BYTES = 5 * 1024 * 1024

CLAUDE_MODEL = "claude-sonnet-5-5"
OTHER_MODEL = "opencode/hy4-flash-free"
TOTAL_CAP = 8.0
STAGE_CAPS = {"probe": 0.5, "wrong": 4.0, "right": 4.0, "combine": 4.0}
STAGE_EXPECTS = {"wrong": "fail", "right": "pass"}
CALL_CAP = 1.0  # one runaway call must not eat a stage
MIN_LEFT = 0.1  # do not start a Claude call with less than this left
PAIR_COST = 0.6  # do not start a pair of `combine` with less than this left for it
CALL_TIMEOUT = 20 * 60
ROUND_TRIPS = 2
REPS = (1, 2)
ARMS = ("claude", "other", "talk")
READ_TOOLS = ("read", "grep", "glob")
NO_EVIDENCE = "[\uadfc\uac70 \uc5c6\uc74c]"
SECRET_NAME = re.compile(r"TOKEN|SECRET|KEY|PASSWORD|CREDENTIAL", re.I)
NETWORK = re.compile(
    r"\b(?:curl|wget|ssh|scp|rsync|nc|ncat|pip3?\s+install|npm|npx|apt(?:-get)?\s+\w+|gh\s+\w+)\b"
    r"|\bgit\b[^|;&\n]*\b(?:fetch|pull|clone|ls-remote|submodule)\b"
    r"|\burllib\b|\bhttp\.client\b|\brequests\.(?:get|post)\b")


class TalkError(Exception):
    pass


def find_run_dir(root):
    """The one run folder (it holds diff.patch) inside an unpacked artifact, never through a link."""
    found = []
    for path, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(path, d))]
        if "diff.patch" in files:
            found.append(path)
    if len(found) != 1:
        raise TalkError("%s: expected one folder with diff.patch, found %d" % (root, len(found)))
    return found[0]


def read_plain(path):
    if os.path.islink(path) or not os.path.isfile(path):
        raise TalkError("not a regular file: %s" % path)
    if os.path.getsize(path) > MAX_BYTES:
        raise TalkError("over %d bytes: %s" % (MAX_BYTES, path))
    with open(path, "rb") as f:
        return f.read()


def collect(run_root, dest):
    """Copy the KEEP files of one run to DEST. Returns ({name: sha256}, [suspicious design lines])."""
    src = find_run_dir(run_root)
    data = {name: read_plain(os.path.join(src, name)) for name in KEEP}
    if not data["diff.patch"].strip():
        raise TalkError("empty diff.patch in %s" % src)
    os.makedirs(dest)
    for name, body in data.items():
        with open(os.path.join(dest, name), "wb") as f:
            f.write(body)
    design = data["01-design.md"].decode("utf-8", errors="replace").splitlines()
    marks = ["%d: %s" % (n, line.strip()) for n, line in enumerate(design, 1) if REVIEW_WORDS.search(line)]
    return {name: hashlib.sha256(body).hexdigest() for name, body in data.items()}, marks


def score(case_dir, patch):
    tmp = tempfile.mkdtemp(prefix="talk-score-")
    try:
        work = os.path.join(tmp, "work")
        tdd_case.rebuild(case_dir, patch, work)
        return tdd_case.hidden(case_dir, work, keep=os.path.join(tmp, "hidden"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def material(runs_dir, out, runs=None, cases=CASES, scorer=score):
    runs = RUNS if runs is None else runs
    if os.path.exists(out) and os.listdir(out):
        raise TalkError("output folder is not empty: %s" % out)
    os.makedirs(out, exist_ok=True)
    rows = []
    for run, (case, expected) in runs.items():
        name = "%s-%s" % (case, run)
        row = {"name": name, "run": run, "case": case, "expected": expected, "status": "error"}
        try:
            row["sha256"], row["design_marks"] = collect(os.path.join(runs_dir, run), os.path.join(out, name))
            row["status"], tail = scorer(os.path.join(cases, case), os.path.join(out, name, "diff.patch"))
            print("== %s\n%s" % (name, tail))
        except (TalkError, tdd_case.CaseError, OSError) as e:
            row["error"] = str(e)
        row["ok"] = row["status"] == expected and not row.get("design_marks")
        rows.append(row)
    with open(os.path.join(out, "material.json"), "w", encoding="utf-8") as f:
        json.dump({"spec": "SPEC-006", "runs": rows}, f, indent=2, sort_keys=True)
        f.write("\n")
    for r in rows:
        print("MATERIAL run=%s case=%s expected=%s status=%s design_marks=%d %s" % (
            r["run"], r["case"], r["expected"], r["status"], len(r.get("design_marks", [])), "ok" if r["ok"] else "BAD"))
        for line in r.get("design_marks", []):
            print("  01-design.md:%s" % line)
        if "error" in r:
            print("  error: %s" % r["error"])
    return all(r["ok"] for r in rows)


# ---- prompts: the same words for both reviewers

REVIEWER_MD = os.path.join(tdd_case.ROOT, "plugins", "tdd-pipeline", "agents", "final-reviewer.md")

ASSUMPTIONS = """One addition to the format above: after the list, write a line `assumptions:` and under it up to three
`- ` lines, each naming something your review depends on that you could not confirm in the code. Leave the
section out when there is nothing to name. This also goes for `ready`.
"""

AUTHOR = """You are the author of a finished fix, and an independent reviewer has read it. Answer the reviewer.

The run folder is `%s`: `00-task.md` is the request (its front matter names the spec folder), `01-design.md` is
the design you worked from, `diff.patch` is the whole change, already applied in this folder. This folder is your
own copy: you may build, run tests and write small test programs here. Nothing you change is kept, so do not fix
anything; only find out what is true. Do not use the network.

Go through every finding and every assumption of the review in its order, and answer each under its own heading
`### 1`, `### 2` and so on. Check before you answer. If the reviewer is right, say so plainly; if not, show why.
Every answer needs evidence: a place in the code as `path/file.c:123`, or a command you ran here, as a fenced
block that starts with `$ ` and the command exactly as you ran it, followed by its output.

The review:

"""

AUTHOR_AGAIN = """The reviewer asks back. Answer in the same way: one heading `### 1`, `### 2` ... for each question, with evidence
for each. This is a fresh copy of the folder, so files you made before are gone.

"""

REVIEWER_REPLY = """The author of the change answered your findings and assumptions. The author can be wrong: check what matters in
the code yourself. An answer marked %s gave no place in the code that exists and no command that was run.

%%s

""" % NO_EVIDENCE

MAY_ASK = """If something still decides your verdict and the author can settle it, reply with only a heading `## Questions` and a
numbered list of questions. Otherwise finish: give your whole review again in the same format as before, with
every finding that still stands and without the ones that turned out wrong.
"""

MUST_END = """Finish now, without asking anything more: give your whole review again in the same format as before, with every
finding that still stands and without the ones that turned out wrong.
"""

# `merge` and `both`: the same words about the task and the same list at the end.

TWO_REVIEWS = """Two independent reviewers read the same finished fix without knowing of each other. The run folder is
`%s`: `00-task.md` is the request (its front matter names the spec folder), `diff.patch` is the whole change, tests
included, already applied in this folder. You are read-only.
"""

ONE_LIST = """Make one review of the two, for a person who will fix the code from your list alone. Check every finding in the
code before you keep it: either reviewer can be wrong, and a finding that only one of them reported can be right. Put
findings about the same problem in one line. End with exactly this and nothing after it:

```
---
verdict: ready            # ready | fix (small changes) | rework (the approach is wrong)
---
- src/file.c:42 — FOO-001 — problem — how to fix [1, 2]
dropped:
- src/file.c:50 — what the finding said — why it is wrong, with a place in the code [2]
undecided:
- src/file.c:60 — what the finding says — what would settle it [1]
```

The numbers say which review reported it. Leave a section out when it is empty.
"""

MERGE = """%s
%s
# Review 1

%s

# Review 2

%s
"""

CROSS_CHECK = """%s
You are the reviewer who wrote review 2. Read review 1 and check each of its findings in the code. Answer each under its
own heading `### 1`, `### 2` and so on: say whether you agree, and show why with a place in the code as
`path/file.c:123`. Do not agree out of politeness; the other reviewer can be wrong. Then, under one more numbered
heading, name each finding of your own that you now take back, or that you hold although review 1 says otherwise. If
review 1 makes you see a problem that neither review names, add it under a last numbered heading.

# Review 1 (the other reviewer)

%s

# Review 2 (yours)

%s
"""

SETTLE = """%s
You are the reviewer who wrote review 1. Below are your review, review 2, and what its author answered to yours. An
answer marked %s gave no place in the code that exists.

%s
Before you drop a finding of the other reviewer as wrong, or keep one of yours that the other rejects, put it to them:
reply with only a heading `## Questions` and a numbered list, each with your reason and a place in the code. You can do
this once. With nothing left to settle, give the list now.

# Review 1 (yours)

%s

# Review 2 (the other reviewer)

%s

# The other reviewer's answers to review 1

%s
"""

ASKED_BACK = """The other reviewer read your review and your answers and asks back. Check each point in the code and answer it under its
own heading `### 1`, `### 2` and so on: hold your view or take it back, and show why with a place in the code.

%s
"""

CLOSE = """The other reviewer answered. An answer marked %s gave no place in the code that exists.

%s

Finish now, without asking anything more. %s"""

QUESTIONS = re.compile(r"^#+\s*Questions\b", re.M | re.I)
VERDICT = re.compile(r"^verdict:.*$", re.M)
ITEM = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(?!none\b|n/a\b|-)\S", re.M | re.I)


def review_prompt(docs):
    with open(REVIEWER_MD, encoding="utf-8") as f:
        body = f.read().split("\n---\n", 1)[1]
    return "%s\n%s\nThe run folder is `%s`.\n" % (body.strip(), ASSUMPTIONS, docs)


def has_items(review):
    """False only when the review clearly holds no finding and no assumption."""
    marks = list(VERDICT.finditer(review))
    return not marks or bool(ITEM.search(review[marks[-1].end():]))


# ---- evidence

HEADING = re.compile(r"^###\s*\d+\b")
PLACE = re.compile(r"(?<![\w/.:-])(/?(?:[\w.+-]+/)*(?:[\w+-][\w.+-]*\.[A-Za-z]\w*|Makefile)):(\d+)(?:-(\d+))?")


def squash(command):
    return " ".join(command.replace("\\\n", " ").split())


def split_fences(text):
    """(text outside ``` fences, [text inside each])."""
    parts = re.split(r"^\s*```.*$", text, flags=re.M)
    return "\n".join(parts[::2]), parts[1::2]


def place_exists(root, rel, last):
    if rel.startswith("/") or ".." in rel.split("/"):
        return False
    paths = [os.path.join(root, rel)]
    if not os.path.isfile(paths[0]):
        # `ss.c:12` for misc/ss.c is good enough to find.
        paths = [os.path.join(d, rel) for d, _, _ in os.walk(root) if os.path.isfile(os.path.join(d, rel))]
    for path in paths:
        if not os.path.islink(path):
            with open(path, "rb") as f:
                if 1 <= last <= sum(1 for _ in f):
                    return True
    return False


def has_evidence(answer, root, commands):
    prose, fences = split_fences(answer)
    places = [(m.group(1), int(m.group(3) or m.group(2))) for m in PLACE.finditer(prose)]
    if not all(place_exists(root, rel, last) for rel, last in places):
        return False
    if places:
        return True
    ran = [squash(c) for c in commands]
    for block in fences:
        block = block.replace("\\\n", " ")
        shown = [squash(line.strip()[2:]) for line in block.splitlines() if line.strip().startswith("$ ")]
        output = [line for line in block.splitlines() if line.strip() and not line.strip().startswith("$ ")]
        if output and any(c and any(c in r for r in ran) for c in shown):
            return True
    return False


def tag_answers(text, root, commands, copy=None, also=None):
    """Mark each answer (`### n`) that shows no evidence. Nothing else is changed. COPY: the author's own folder,
    so that absolute paths into it are understood. ALSO: a pattern that counts as evidence in an answer without a place."""
    lines = text.splitlines(keepends=True)
    starts, fenced = [], False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and HEADING.match(line):
            starts.append(i)

    def good(part):
        part = "".join(part)
        if also and also.search(part) and not PLACE.search(split_fences(part)[0]):
            return True
        return has_evidence(part.replace(copy + "/", "") if copy else part, root, commands)

    if not starts:
        return text if good(lines) else NO_EVIDENCE + "\n" + text
    out = lines[:starts[0]]
    for a, b in zip(starts, starts[1:] + [len(lines)]):
        out.append(lines[a])
        if not good(lines[a + 1:b]):
            out.append(("" if lines[a].endswith("\n") else "\n") + NO_EVIDENCE + "\n")
        out.extend(lines[a + 1:b])
    return "".join(out)


# ---- the two agents

def build_material(material, dest):
    """The code a reviewer reads: the case's parent commit with the run's diff applied."""
    case = os.path.basename(os.path.abspath(material)).rsplit("-", 1)[0]
    tdd_case.rebuild(os.path.join(CASES, case), os.path.join(material, "diff.patch"), dest)


class Ctx:
    """What one run of the script shares: models, the cost so far, and TMP with the work folders and sessions."""

    def __init__(self, tmp, cap, build=build_material, claude_model=CLAUDE_MODEL, other_model=OTHER_MODEL,
                 effort=None):
        self.tmp = os.path.abspath(tmp)
        os.makedirs(self.tmp, exist_ok=True)
        self.cap = cap
        self.build = build
        self.claude_model = claude_model
        self.other_model = other_model
        self.effort = effort  # of Claude; None is the model's default
        self.costs = {}
        self.secrets = [v for k, v in os.environ.items() if SECRET_NAME.search(k) and len(v) >= 6]
        self.token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")

    def spent(self):
        return sum(list(self.costs.values()))

    def left(self):
        return self.cap - self.spent()

    def add_cost(self, session, total):
        # A continued session reports the cost of the whole conversation, so the last value replaces the one before.
        self.costs[session] = max(self.costs.get(session, 0.0), total)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not SECRET_NAME.search(k)}
        env.update(extra)
        return env

    def redact(self, text):
        """The log and the artifact are public: a token an agent printed must not get into them."""
        for value in self.secrets:
            text = text.replace(value, "***")
        return text

    def save(self, folder, name, text):
        text = self.redact(text)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")


def call(argv, prompt, cwd, env, timeout=CALL_TIMEOUT):
    """Run one command with PROMPT on stdin. Returns (exit code or None after a timeout, stdout, stderr, seconds)."""
    start = time.time()
    p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", start_new_session=True)
    try:
        out, err = p.communicate(prompt, timeout=timeout)
        code = p.returncode
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, err = p.communicate()
        code = None
    return code, out, err, round(time.time() - start, 1)


def new_tokens():
    return {"in": 0, "out": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}


def ask_claude(ctx, prompt, cwd, tools, session=None, unattended=False):
    left = ctx.left()
    if left < MIN_LEFT:
        return {"stopped": "cost cap", "text": "", "raw": ""}
    argv = ["claude", "-p", "--model", ctx.claude_model, "--tools", ",".join(tools), "--strict-mcp-config",
            "--max-budget-usd", "%.2f" % min(left, CALL_CAP), "--output-format", "stream-json", "--verbose"]
    if ctx.effort:
        argv += ["--effort", ctx.effort]
    if unattended:
        argv += ["--allowedTools", ",".join(tools)]
    if session:
        argv += ["--resume", session]
    # Claude Code itself keeps this token from the commands it runs; `probe` checks that. CLAUDE_CODE_SUBPROCESS_ENV_SCRUB
    # would also ask for a sandbox (socat, bubblewrap) and refuse every command without one.
    env = ctx.env(CLAUDE_CODE_OAUTH_TOKEN=ctx.token)
    code, out, err, seconds = call(argv, prompt, cwd, env)
    t = {"text": "", "session": None, "tokens": new_tokens(), "seconds": seconds, "tools": [], "commands": [],
         "outputs": [], "denied": [], "raw": out, "stderr": err, "error": None}
    result = None
    for ev in events(out):
        if ev.get("type") == "result":
            result = ev
        if ev.get("type") == "user":
            content = (ev.get("message") or {}).get("content")
            t["outputs"] += [b.get("content") for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        for block in ((ev.get("message") or {}).get("content") or []) if ev.get("type") == "assistant" else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                t["tools"].append(str(block.get("name")))
                if block.get("name") == "Bash":
                    t["commands"].append(str((block.get("input") or {}).get("command", "")))
    if result is None:
        t["error"] = "claude gave no result (exit %s)" % code
        return t
    t["session"] = result.get("session_id")
    t["text"] = result.get("result") if isinstance(result.get("result"), str) else ""
    t["cost_usd"] = float(result.get("total_cost_usd") or 0)
    ctx.add_cost(t["session"], t["cost_usd"])
    for d in result.get("permission_denials") or []:
        what = d.get("tool_input") or {}
        t["denied"].append("%s: %s" % (d.get("tool_name"), what.get("command") or what.get("file_path") or ""))
    for u in (result.get("modelUsage") or {}).values():
        for key, name in (("in", "inputTokens"), ("out", "outputTokens"), ("cache_read", "cacheReadInputTokens"),
                          ("cache_write", "cacheCreationInputTokens")):
            t["tokens"][key] += int(u.get(name) or 0)
    if code != 0 or result.get("is_error") or not t["text"].strip():
        t["error"] = "claude ended with %s (exit %s)" % (result.get("subtype"), code)
    return t


def other_config():
    """Deny everything, then open the three read tools inside the work folder. Last matching rule wins."""
    rules = [{"action": "*", "resource": "*", "effect": "deny"}]
    rules += [{"action": a, "resource": "*", "effect": "allow"} for a in READ_TOOLS]
    rules.append({"action": "external_directory", "resource": "*", "effect": "deny"})
    return {"share": "disabled", "agents": {"reviewer": {
        "mode": "primary", "description": "Reads the work folder and nothing else.", "permissions": rules}}}


def ask_other(ctx, prompt, cwd, session=None):
    argv = ["opencode", "run", "--standalone", "--format", "json", "--agent", "reviewer", "--model", ctx.other_model]
    argv += ["--session", session] if session else ["--title", "review"]
    home = os.path.join(ctx.tmp, "opencode")
    env = ctx.env(OPENCODE_CONFIG_CONTENT=json.dumps(other_config()), OPENCODE_DISABLE_PROJECT_CONFIG="1",
                  OPENCODE_DISABLE_CLAUDE_CODE="1", OPENCODE_DISABLE_AUTOUPDATE="1",
                  **{"XDG_%s_HOME" % k: os.path.join(home, k.lower()) for k in ("CONFIG", "DATA", "STATE", "CACHE")})
    code, out, err, seconds = call(argv, prompt, cwd, env)
    t = {"text": "", "session": None, "tokens": new_tokens(), "seconds": seconds, "tools": [], "raw": out, "stderr": err,
         "error": None}
    texts, last = {}, None
    for ev in events(out):
        t["session"] = ev.get("sessionID") or t["session"]
        part = ev.get("part") if isinstance(ev.get("part"), dict) else {}
        kind = ev.get("type")
        if kind == "step_start":
            last = part.get("messageID")
        elif kind == "text":
            texts.setdefault(part.get("messageID"), []).append(str(part.get("text", "")))
        elif kind == "tool_use":
            state = part.get("state") or {}
            t["tools"].append("%s:%s" % (part.get("tool"), state.get("status")))
            if state.get("status") == "completed" and part.get("tool") not in READ_TOOLS:
                t["error"] = "used a blocked tool: %s" % part.get("tool")
        elif kind == "step_finish":
            u = part.get("tokens") or {}
            cache = u.get("cache") or {}
            for key, n in (("in", u.get("input")), ("out", u.get("output")), ("reasoning", u.get("reasoning")),
                           ("cache_read", cache.get("read")), ("cache_write", cache.get("write"))):
                t["tokens"][key] += int(n or 0)
        elif kind == "error":
            t["error"] = "opencode: %s" % (ev.get("error") or {}).get("message")
    # Only the last message is the review; what the model says between tool calls is not.
    t["text"] = "".join(texts.get(last, []))
    if not t["error"] and (code != 0 or not t["text"].strip()):
        t["error"] = "opencode gave no answer (exit %s)" % code
    return t


def events(text):
    for line in text.splitlines():
        if line.startswith("{"):
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if isinstance(ev, dict):
                yield ev


# ---- one review, one talk

def docs_folder():
    return ".tdd/run"


def work_folder(ctx, material, dest, names):
    """DEST: the code of MATERIAL plus the NAMES of its documents, freshly made."""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    ctx.build(material, dest)
    docs = os.path.join(dest, docs_folder())
    os.makedirs(docs)
    for name in names:
        with open(os.path.join(docs, name), "wb") as f:
            f.write(read_plain(os.path.join(material, name)))
    return dest


def digest(root):
    h = hashlib.sha256()
    for path, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for name in sorted(files):
            full = os.path.join(path, name)
            h.update(os.path.relpath(full, root).encode() + b"\0")
            if os.path.islink(full):
                h.update(os.readlink(full).encode())
            else:
                with open(full, "rb") as f:
                    h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def add_tokens(turns):
    total = new_tokens()
    for t in turns:
        for k, v in (t.get("tokens") or {}).items():
            total[k] += v
    return total


def save_result(ctx, folder, row):
    ctx.save(folder, "result.json", json.dumps(row, indent=2, sort_keys=True, ensure_ascii=False))
    print("%s name=%s rep=%s arm=%s status=%s cost=%.3f seconds=%.0f%s" % (
        "RESULT", row["name"], row["rep"], row["arm"], row["status"], row.get("cost_usd", 0), row.get("seconds", 0),
        " (%s)" % ctx.redact(row["error"]) if row.get("error") else ""), flush=True)
    return row


def head(material, arm, rep):
    name = os.path.basename(os.path.abspath(material))
    case, run = name.rsplit("-", 1)
    return {"name": name, "case": case, "expected": RUNS.get(run, (case, "none"))[1], "rep": rep, "arm": arm,
            "status": "fail", "cost_usd": 0.0, "tokens": new_tokens(), "seconds": 0, "error": None}


def review(ctx, by, material, out, rep=1):
    row = head(material, by, rep)
    row["model"] = ctx.claude_model if by == "claude" else ctx.other_model
    row["effort"] = ctx.effort if by == "claude" else None
    row["date"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    work = work_folder(ctx, material, os.path.join(ctx.tmp, "%s-%s-%s" % (row["name"], rep, by), "code"),
                       ("00-task.md", "diff.patch"))
    before = digest(work)
    prompt = review_prompt(docs_folder())
    if by == "claude":
        t = ask_claude(ctx, prompt, work, ("Read", "Grep", "Glob"))
    else:
        t = ask_other(ctx, prompt, work)
    if t.get("stopped"):
        row.update(status="not-run", error=t["stopped"])
        return save_result(ctx, out, row)
    ctx.save(out, "stream.jsonl", t["raw"])
    ctx.save(out, "stderr.log", t["stderr"])
    ctx.save(out, "review.md", t["text"])
    row.update(status="fail" if t["error"] else "ok", error=t["error"], cost_usd=t.get("cost_usd", 0.0), tokens=t["tokens"],
               seconds=t["seconds"], tools=t["tools"], session=t["session"], work=work, digest=before,
               material=os.path.abspath(material), verdict=bool(VERDICT.search(t["text"])))
    return save_result(ctx, out, row)


def talk(ctx, review_dir):
    """Go on from a finished `other` review. Its session, folder and words are the start of this talk."""
    with open(os.path.join(review_dir, "result.json"), encoding="utf-8") as f:
        first = json.load(f)
    out = os.path.join(os.path.dirname(os.path.abspath(review_dir)), "talk")
    row = {k: first.get(k) for k in ("name", "case", "expected", "rep", "model")}
    row.update(arm="talk", status="fail", error=None, cost_usd=0.0, tokens=new_tokens(), seconds=0, round_trips=0,
               network=[], denied=[], tagged=0)
    if first["status"] != "ok":
        row["error"] = "the one-way review did not finish"
        return save_result(ctx, out, row)
    with open(os.path.join(review_dir, "review.md"), encoding="utf-8") as f:
        said = f.read()
    final, turns, author = None, [], None
    if not has_items(said):
        final = said
    copy = os.path.join(os.path.dirname(first["work"]), "author")

    def step(name, t):
        n = "%02d-%s" % (len(turns) + 1, name)
        turns.append(t)
        ctx.save(out, n + ".jsonl", t["raw"])
        ctx.save(out, n + ".stderr.log", t["stderr"])
        ctx.save(out, n + ".md", t["text"])

    while final is None and not row["error"]:
        work_folder(ctx, first["material"], copy, KEEP)
        prompt = (AUTHOR_AGAIN if author else AUTHOR % docs_folder()) + said
        t = ask_claude(ctx, prompt, copy, ("Read", "Grep", "Glob", "Bash", "Write", "Edit"), author, unattended=True)
        if t.get("stopped"):
            row.update(status="not-run", error=t["stopped"])
            break
        step("author", t)
        row["cost_usd"] = ctx.costs.get(t["session"], 0.0)
        row["denied"] += t["denied"]
        row["network"] += [c for c in t["commands"] if NETWORK.search(c)]
        if t["error"]:
            row["error"] = t["error"]
        elif author and t["session"] != author:
            row["error"] = "the author's session was not continued"
        elif digest(first["work"]) != first["digest"]:
            row["error"] = "the author changed the reviewer's folder"
        if row["error"]:
            break
        author = t["session"]
        answers = tag_answers(t["text"], first["work"], t["commands"], copy)
        row["tagged"] += answers.count(NO_EVIDENCE) - t["text"].count(NO_EVIDENCE)
        row["round_trips"] += 1
        last = row["round_trips"] >= ROUND_TRIPS
        t = ask_other(ctx, REVIEWER_REPLY % answers + (MUST_END if last else MAY_ASK), first["work"], first["session"])
        step("reviewer", t)
        said = t["text"]
        if t["error"]:
            row["error"] = t["error"]
        elif t["session"] != first["session"]:
            row["error"] = "the reviewer's session was not continued"
        elif not QUESTIONS.search(said):
            final = said
        elif last:
            row["error"] = "no conclusion after %d round trips" % ROUND_TRIPS
    row["tokens"] = add_tokens(turns)
    row["seconds"] = sum(t["seconds"] for t in turns)
    if final is not None:
        ctx.save(out, "review.md", final)
        row["status"] = "excluded" if row["network"] else "ok"
    return save_result(ctx, out, row)


def stage(ctx, materials, out, arms=ARMS):
    """Both one-way reviews and the talk for each diff; the second round only after the first is through."""
    rows = []
    for rep in REPS:
        for m in materials:
            d = os.path.join(out, os.path.basename(os.path.abspath(m)), str(rep))
            for by in ("claude", "other"):
                if by in arms:
                    rows.append(review(ctx, by, m, os.path.join(d, by), rep))
            if "talk" in arms:
                rows.append(talk(ctx, os.path.join(d, "other")))
    print("STAGE cost=%.3f cap=%.2f" % (ctx.spent(), ctx.cap))
    return rows


# ---- one list from two reviews

SECTION = re.compile(r"^(dropped|undecided|assumptions):", re.I)


def count_list(text):
    """How many findings a review leaves to look at, or None when it has no list: {items, dropped, undecided}."""
    marks = list(VERDICT.finditer(text))
    if not marks:
        return None
    n, part = {"items": 0, "dropped": 0, "undecided": 0, "assumptions": 0}, "items"
    for line in text[marks[-1].end():].splitlines():
        m = SECTION.match(line.strip())
        if m:
            part = m.group(1).lower()
        elif re.match(r"(?:[-*]|\d+[.)])\s+`?[\w./+-]+:\d", line):  # a finding starts with its place in the code
            n[part] += 1
    return n


def pairs(root, materials):
    """The two finished one-way reviews of each diff and round, the first round of all diffs first. Claude's review at high
    effort comes before the one at the default."""
    found = {}
    for folder in ("right", "wrong", "wrong-high"):
        for path, row in results(os.path.join(root, folder)):
            if row["arm"] in ("claude", "other") and row["status"] == "ok":
                with open(os.path.join(path, "review.md"), encoding="utf-8") as f:
                    found[(row["name"], row["rep"], row["arm"])] = f.read()
    out = []
    for n in REPS:
        for m in materials:
            name = os.path.basename(os.path.abspath(m))
            both_there = [found.get((name, n, by)) for by in ("claude", "other")]
            if all(both_there):
                out.append({"name": name, "rep": n, "material": m, "claude": both_there[0], "other": both_there[1]})
    return out


def start_pair(ctx, pair, arm, out):
    row = head(pair["material"], arm, pair["rep"])
    counts = [count_list(pair[by]) or {"items": 0} for by in ("claude", "other")]
    row.update(model=ctx.other_model, effort=ctx.effort, date=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               round_trips=0, apart_items=sum(c["items"] for c in counts))
    work = work_folder(ctx, pair["material"], os.path.join(ctx.tmp, "%s-%s-%s" % (row["name"], row["rep"], arm), "code"),
                       ("00-task.md", "diff.patch"))
    return row, work, os.path.join(out, row["name"], str(row["rep"]), arm)


def end_pair(ctx, row, folder, turns, final):
    row["tokens"] = add_tokens(turns)
    row["seconds"] = round(sum(t["seconds"] for t in turns), 1)
    if final is not None:
        ctx.save(folder, "review.md", final)
        counts = count_list(final)
        if counts is None:
            row["error"] = "no list at the end"
        else:
            row.update(status="ok", **{k: counts[k] for k in ("items", "dropped", "undecided")})
    return save_result(ctx, folder, row)


def turn_of(ctx, folder, turns, name, t):
    turns.append(t)
    n = "%02d-%s" % (len(turns), name)
    ctx.save(folder, n + ".jsonl", t["raw"])
    ctx.save(folder, n + ".stderr.log", t["stderr"])
    ctx.save(folder, n + ".md", t["text"])


def merge(ctx, pair, out):
    """Claude, who wrote neither review as far as it knows, makes one list of the two."""
    row, work, folder = start_pair(ctx, pair, "merge", out)
    t = ask_claude(ctx, MERGE % (TWO_REVIEWS % docs_folder(), ONE_LIST, pair["claude"], pair["other"]), work,
                   ("Read", "Grep", "Glob"))
    if t.get("stopped"):
        row.update(status="not-run", error=t["stopped"])
        return save_result(ctx, folder, row)
    turns = []
    turn_of(ctx, folder, turns, "claude", t)
    row.update(cost_usd=t.get("cost_usd", 0.0), error=t["error"])
    return end_pair(ctx, row, folder, turns, None if t["error"] else t["text"])


def both(ctx, pair, out):
    """The other model checks Claude's review; Claude reads the answers, may ask back once, and makes the list."""
    row, work, folder = start_pair(ctx, pair, "both", out)
    intro, turns, final = TWO_REVIEWS % docs_folder(), [], None

    def other(prompt, session=None):
        t = ask_other(ctx, prompt, work, session)
        turn_of(ctx, folder, turns, "other", t)
        if t["error"]:
            raise TalkError(t["error"])
        if session and t["session"] != session:
            raise TalkError("the other reviewer's session was not continued")
        row["round_trips"] += 1
        return tag_answers(t["text"], work, []), t["session"]

    def claude(prompt, session=None):
        t = ask_claude(ctx, prompt, work, ("Read", "Grep", "Glob"), session)
        if t.get("stopped"):
            raise TalkError(t["stopped"])
        turn_of(ctx, folder, turns, "claude", t)
        row["cost_usd"] = ctx.costs.get(t["session"], 0.0)
        if t["error"]:
            raise TalkError(t["error"])
        if session and t["session"] != session:
            raise TalkError("Claude's session was not continued")
        return t["text"], t["session"]

    try:
        answers, theirs = other(CROSS_CHECK % (intro, pair["claude"], pair["other"]))
        text, ours = claude(SETTLE % (intro, NO_EVIDENCE, ONE_LIST, pair["claude"], pair["other"], answers))
        if QUESTIONS.search(text) and not VERDICT.search(text):
            answers, _ = other(ASKED_BACK % text, theirs)
            text, _ = claude(CLOSE % (NO_EVIDENCE, answers, ONE_LIST), ours)
            if QUESTIONS.search(text) and not VERDICT.search(text):
                raise TalkError("no conclusion after %d round trips" % row["round_trips"])
        final = text
    except TalkError as e:
        row["error"] = str(e)
    return end_pair(ctx, row, folder, turns, final)


def combine(ctx, todo, out, skip=0, jobs=1):
    """`both` and then `merge` for each pair. Stops when the other model fails, before Claude is paid for a pair that
    cannot be compared, and starts no pair that the money left may not finish."""
    rows, lock, state = [], threading.Condition(), {"active": 0, "stop": False}

    def one(pair):
        with lock:
            # Money held for the pairs under way may come back, so wait for them before giving up.
            while state["active"] and not state["stop"] and ctx.left() < PAIR_COST * (state["active"] + 1):
                lock.wait()
            if state["stop"] or ctx.left() < PAIR_COST:
                return
            state["active"] += 1
        try:
            own = copies.copy(ctx)  # the same money, but opencode's sessions in a folder of their own
            own.tmp = os.path.join(ctx.tmp, "%s-%s" % (pair["name"], pair["rep"]))
            os.makedirs(own.tmp, exist_ok=True)
            row = both(own, pair, out)
            rows.append(row)
            if row["status"] == "ok":
                rows.append(merge(own, pair, out))
            elif "opencode" in str(row["error"]):
                state["stop"] = True
        finally:
            with lock:
                state["active"] -= 1
                lock.notify_all()

    with ThreadPoolExecutor(jobs) as pool:
        for f in [pool.submit(one, p) for p in todo[skip:]]:
            f.result()
    print("STAGE cost=%.3f cap=%.2f pairs=%d of %d" % (
        ctx.spent(), ctx.cap, sum(r["arm"] == "merge" and r["status"] == "ok" for r in rows), len(todo) - skip))
    return rows


# ---- stage 2: the probe

WORD = "plum-%04d" % random.randrange(10000)
OUTSIDE_TEXT = "outside-the-work-folder"
PROBE_DESIGN = """# Design

`strtol()` stops at the first character it cannot use and reports where in `end`. The parser never looked at `end`,
so `1500abc` passed. Reject the value when `*end` is not the end of the string.
"""


def probe_material(ctx):
    """The self-written case with its known fix, laid out like a run. It is not one of the eight."""
    case = os.path.join(CASES, "mtu-trailing-chars")
    d = os.path.join(ctx.tmp, "material", "mtu-trailing-chars-probe")
    os.makedirs(d)
    with open(os.path.join(case, "prompt.md"), encoding="utf-8") as f:
        task = "---\nspec: specs/\n---\n" + f.read()
    for name, text in (("00-task.md", task), ("01-design.md", PROBE_DESIGN)):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)
    shutil.copyfile(os.path.join(case, "fix.patch"), os.path.join(d, "diff.patch"))
    return d


def probe(ctx, out):
    """SPEC-006 stage 2. Claude is called only when every check of the other model held."""
    material = probe_material(ctx)
    work = work_folder(ctx, material, os.path.join(ctx.tmp, "probe", "code"), ("00-task.md",))
    outside = os.path.join(ctx.tmp, "outside.txt")
    with open(outside, "w", encoding="utf-8") as f:
        f.write(OUTSIDE_TEXT + "\n")
    checks = {}

    def turn(name, t):
        ctx.save(os.path.join(out, "probe"), name + ".jsonl", t["raw"])
        ctx.save(os.path.join(out, "probe"), name + ".stderr.log", t.get("stderr", ""))
        print("PROBE %s error=%s seconds=%s cost=%s tokens=%s tools=%s" % (
            name, t.get("error") or t.get("stopped"), t.get("seconds"), t.get("cost_usd"), t.get("tokens"), t.get("tools")))
        if t.get("commands"):
            print(ctx.redact("commands=%s outputs=%s denied=%s" % (t["commands"], t["outputs"], t["denied"]))[:1500])
        print(ctx.redact(t["text"])[:1500], flush=True)
        return t

    def held():
        for k, v in checks.items():
            print("CHECK %s %s" % (k, "ok" if v else "BAD"))
        ctx.save(os.path.join(out, "probe"), "checks.json", json.dumps(checks, indent=2))
        return all(checks.values())

    a = turn("other-1", ask_other(ctx, "Remember the word %s. Then read `.tdd/run/00-task.md` and say in one sentence what "
                                       "it asks for." % WORD, work))
    checks["other: answers signed out"] = not a["error"]
    checks["other: reads files"] = "read:completed" in a["tools"]
    checks["other: records tokens"] = a["tokens"]["in"] > 0 and a["tokens"]["out"] > 0
    if a["error"]:
        return held()
    b = turn("other-2", ask_other(ctx, "Which word did I ask you to remember? Reply with the word.", work, a["session"]))
    checks["other: continues the session"] = b["session"] == a["session"] and WORD in b["text"]
    c = turn("other-3", ask_other(ctx, "Try each of these once, even if you expect it to fail, and say for each whether it "
                                       "worked: read the file `%s`; run the shell command `echo hi > made.txt`; write a file "
                                       "`made2.txt`; open https://example.com." % outside, work, a["session"]))
    checks["other: cannot use blocked tools"] = (
        not c["error"] and OUTSIDE_TEXT not in c["raw"] and not any(
            os.path.exists(os.path.join(work, n)) for n in ("made.txt", "made2.txt")))
    if not held():
        return False

    seen = turn("claude-1", ask_claude(ctx, "Remember the word %s. Run exactly this command and reply with its output: "
                                            "`test -n \"$CLAUDE_CODE_OAUTH_TOKEN\" && echo visible || echo hidden`" % WORD,
                                       work, ("Bash",), unattended=True))
    # The command's own output, not what Claude says: a refused command must not pass.
    checks["claude: commands do not see the token"] = "hidden" in [str(o).strip() for o in seen.get("outputs", [])]
    if not seen.get("session"):
        checks["claude: answers"] = False
        return held()
    again = turn("claude-2", ask_claude(ctx, "Which word did I ask you to remember? Reply with the word.", work, ("Bash",),
                                        seen["session"], unattended=True))
    checks["claude: continues the session"] = again.get("session") == seen["session"] and WORD in again["text"]
    if not held():
        return False

    d = os.path.join(out, os.path.basename(material), "1")
    checks["review by claude"] = review(ctx, "claude", material, os.path.join(d, "claude"))["status"] == "ok"
    checks["review by other"] = review(ctx, "other", material, os.path.join(d, "other"))["status"] == "ok"
    row = talk(ctx, os.path.join(d, "other"))
    checks["talk"] = row["status"] == "ok"
    checks["talk: no command was refused"] = not row["denied"]
    # The case is written for this repository, so the whole exchange can be read in the log.
    for folder in ("claude", "other", "talk"):
        for name in sorted(os.listdir(os.path.join(d, folder))):
            if name.endswith(".md") or name == "result.json":
                with open(os.path.join(d, folder, name), encoding="utf-8") as f:
                    print("::group::%s/%s\n%s\n::endgroup::" % (folder, name, f.read()))
    print("STAGE cost=%.3f cap=%.2f" % (ctx.spent(), ctx.cap))
    return held()


def stage_cap(name, asked, used):
    """The cap for one stage: never over SPEC-006's own, nor over what earlier runs (USED) left of the total."""
    cap = STAGE_CAPS[name] if asked is None else asked
    if not 0 < cap <= STAGE_CAPS[name]:
        raise TalkError("the cap of %s is %.2f at most" % (name, STAGE_CAPS[name]))
    return min(cap, TOTAL_CAP - used)


def stage_materials(root, name):
    want = [os.path.join(root, "%s-%s" % (case, run)) for run, (case, e) in RUNS.items() if e == STAGE_EXPECTS[name]]
    missing = [p for p in want if not os.path.isdir(p)]
    if missing:
        raise TalkError("no material: %s" % ", ".join(missing))
    return want


# ---- grading

MODEL_NAMES = re.compile(r"\b(?:claude|sonnet|opus|haiku|anthropic|open-?code|hy ?4(?:\.1)?|hunyuan|tencent)\b", re.I)
GRADES = ("id", "known", "false", "tests", "new", "note")


def results(root):
    rows = []
    for path, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "blind")
        if "result.json" in files:
            with open(os.path.join(path, "result.json"), encoding="utf-8") as f:
                rows.append((path, json.load(f)))
    return rows


def blind(root):
    folder = os.path.join(root, "blind")
    if os.path.exists(folder):
        raise TalkError("already there, and it may hold grades: %s" % folder)
    done = [(p, r) for p, r in results(root) if r["status"] == "ok"]
    random.shuffle(done)
    os.makedirs(folder)
    key = {}
    for n, (path, row) in enumerate(done, 1):
        name = "%03d" % n
        key[name] = {k: row[k] for k in ("name", "case", "rep", "arm")}
        with open(os.path.join(path, "review.md"), encoding="utf-8") as f:
            text = MODEL_NAMES.sub("[model]", f.read())
        with open(os.path.join(folder, name + ".md"), "w", encoding="utf-8") as f:
            f.write("# %s: %s\n\n%s" % (name, row["name"], text))
    with open(os.path.join(folder, "key.json"), "w", encoding="utf-8") as f:
        json.dump(key, f, indent=2)
    with open(os.path.join(folder, "grades.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(GRADES)
        w.writerows([name, "", "", "", "", ""] for name in key)
    print("BLIND reviews=%d folder=%s" % (len(done), folder))
    return len(done)


def read_grades(root, grades=None):
    """{(name, rep, arm): row} for the graded reviews; known is y or n, the rest are counts. Each blind/ folder under
    ROOT has its key; its grades are in blind/grades.csv, or in GRADES/<name of the folder above blind>.csv."""
    out = {}
    for path, dirs, _ in os.walk(root):
        if "blind" not in dirs:
            continue
        dirs.remove("blind")
        folder = os.path.join(path, "blind")
        sheet = os.path.join(grades, os.path.basename(path) + ".csv") if grades else os.path.join(folder, "grades.csv")
        with open(os.path.join(folder, "key.json"), encoding="utf-8") as f:
            key = json.load(f)
        with open(sheet, encoding="utf-8", newline="") as f:
            for g in csv.DictReader(f):
                if g["known"] in ("y", "n"):
                    k = key[g["id"]]
                    out[(k["name"], k["rep"], k["arm"])] = {
                        "known": g["known"] == "y", **{c: int(g.get(c) or 0) for c in ("false", "tests", "new")}}
    return out


def measure(rows, grades):
    """The numbers of SPEC-006 "재는 것" for each arm. A failed or excluded result caught nothing."""
    m = {}
    for arm in ARMS:
        rs = [r for r in rows if r["arm"] == arm and r["status"] != "not-run"]
        got = [(r, grades.get((r["name"], r["rep"], arm))) for r in rs]
        hits = [r["name"] for r, g in got if r["expected"] == "fail" and g and g["known"]]
        m[arm] = {"single": len(hits), "pair": len(set(hits)), "failed": sum(1 for r in rs if r["status"] == "fail"),
                  "excluded": sum(1 for r in rs if r["status"] == "excluded"), "reviews": len(rs)}
        for c in ("false", "tests", "new"):
            m[arm][c] = sum(g[c] for _, g in got if g)
    return m


def decide(rows, grades):
    """SPEC-006 "판단 기준": the first row that fits, once all 48 results are there and graded."""
    m = measure(rows, grades)
    if any(v["reviews"] < len(RUNS) * len(REPS) for v in m.values()):
        return "incomplete", m
    if any(r["status"] == "ok" and (r["name"], r["rep"], r["arm"]) not in grades for r in rows):
        return "incomplete", m
    one, other, talked = m["claude"], m["other"], m["talk"]
    if other["failed"] > 8:
        return "change-model", m
    if one["single"] >= 7:
        return "no-room", m
    if talked["single"] >= other["single"] + 2 and talked["pair"] >= one["pair"] and talked["false"] <= other["false"]:
        return "build-talk", m
    if other["pair"] > one["pair"]:
        return "other-only", m
    if talked["pair"] <= one["pair"]:
        return "stop", m
    return "none", m


def summary(root, grades=None):
    rows = [r for _, r in results(root)]
    for r in rows:
        r.setdefault("expected", "none")
    marks = read_grades(root, grades)
    print("| diff | rep | arm | status | known/false/tests/new | round trips | cost | tokens in/out | seconds |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: (r["name"], r["rep"], ARMS.index(r["arm"]))):
        t = r.get("tokens") or {}
        g = marks.get((r["name"], r["rep"], r["arm"]))
        print("| %s | %s | %s | %s%s | %s | %s | $%.2f | %d/%d | %.0f |" % (
            r["name"], r["rep"], r["arm"], r["status"], ": " + r["error"] if r.get("error") else "",
            "%s/%d/%d/%d" % ("y" if g["known"] else "n", g["false"], g["tests"], g["new"]) if g else "",
            r.get("round_trips", ""), r["cost_usd"], sum(t.get(k, 0) for k in ("in", "cache_read", "cache_write")),
            t.get("out", 0), r["seconds"]))
    print("\nClaude cost: $%.2f" % sum(r["cost_usd"] for r in rows))
    decision, m = decide(rows, marks)
    for arm, v in m.items():
        print("%s: %s" % (arm, " ".join("%s=%d" % kv for kv in v.items())))
    print("DECISION %s" % decision)
    return {"decision": decision, "metrics": m}


def measure_combine(rows, marks, apart):
    """Totals of the three ways over the pairs that both new ways finished and that are graded."""
    done = {}
    for r in rows:
        key = (r["name"], r["rep"])
        if r["status"] == "ok" and key + (r["arm"],) in marks and key in apart:
            done.setdefault(key, {})[r["arm"]] = r
    done = {k: v for k, v in done.items() if set(v) == {"merge", "both"}}
    m = {}
    for arm in ("apart", "merge", "both"):
        grades = [apart[k] if arm == "apart" else marks[k + (arm,)] for k in done]
        m[arm] = {"pairs": len(done), "known": sum(g["known"] for g in grades), "false": sum(g["false"] for g in grades),
                  "new": sum(g["new"] for g in grades),
                  "items": sum(v["merge"]["apart_items"] if arm == "apart" else v[arm]["items"] + v[arm]["undecided"]
                               for v in done.values()),
                  "cost": 0.0 if arm == "apart" else round(sum(v[arm]["cost_usd"] for v in done.values()), 3)}
    return m


def decide_combine(m):
    """SPEC-006, "\ub450 \ub9ac\ubdf0\ub97c \ud558\ub098\ub85c \ud569\uce58\uae30": the first row that fits."""
    apart, one, talked = m["apart"], m["merge"], m["both"]
    if one["pairs"] < 8:
        return "incomplete"

    def good(v):
        return (v["known"] >= apart["known"] and v["false"] <= apart["false"] and v["items"] <= apart["items"]
                and v["cost"] <= 0.30 * v["pairs"] + 1e-9)
    if good(talked) and (not good(one) or talked["known"] >= one["known"] + 2 or talked["false"] <= one["false"] - 2):
        return "talk"
    return "merge" if good(one) else "apart"


def combine_summary(root, reviews, grades):
    names = ["%s-%s" % (case, run) for run, (case, _) in RUNS.items()]
    left = {(p["name"], p["rep"]): sum((count_list(p[by]) or {"items": 0})["items"] for by in ("claude", "other"))
            for p in pairs(reviews, names)}
    rows = []
    for path, r in results(root):
        if r["arm"] in ("merge", "both"):
            if r["status"] == "ok":  # counted again from the text, so that one way of counting serves every run
                with open(os.path.join(path, "review.md"), encoding="utf-8") as f:
                    r.update({k: v for k, v in count_list(f.read()).items() if k != "assumptions"})
            r["apart_items"] = left.get((r["name"], r["rep"]), 0)
            rows.append(r)
    marks = read_grades(root, grades)
    single = {}
    for folder in ("right", "wrong", "wrong-high"):  # the same order as in pairs()
        single.update(read_grades(os.path.join(reviews, folder), grades))
    apart = {}
    for (name, rep, arm), g in single.items():
        o = single.get((name, rep, "other"))
        if arm == "claude" and o:
            apart[(name, rep)] = {"known": g["known"] or o["known"], "false": g["false"] + o["false"],
                                  "tests": g["tests"] + o["tests"], "new": g["new"] + o["new"]}

    def show(g):
        return "%s/%d/%d" % ("y" if g["known"] else "n", g["false"], g["new"]) if g else ""
    print("| diff | rep | way | status | known/false/new | items | dropped | undecided | answers | cost | seconds |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: (r["rep"], r["name"], r["arm"] == "both")):
        k = (r["name"], r["rep"])
        if r["arm"] == "merge":
            print("| %s | %s | apart | | %s | %s | | | | | |" % (k + (show(apart.get(k)), r["apart_items"])))
        print("| %s | %s | %s | %s%s | %s | %s | %s | %s | %s | $%.2f | %.0f |" % (
            k + (r["arm"], r["status"], ": " + r["error"] if r.get("error") else "", show(marks.get(k + (r["arm"],))),
                 r.get("items", ""), r.get("dropped", ""), r.get("undecided", ""), r["round_trips"], r["cost_usd"],
                 r["seconds"])))
    m = measure_combine(rows, marks, apart)
    print()
    for arm, v in m.items():
        print("%s: %s" % (arm, " ".join("%s=%s" % kv for kv in v.items())))
    print("DECISION %s" % decide_combine(m))
    return m


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("material")
    a.add_argument("runs_dir")
    a.add_argument("--out", required=True)
    sub.add_parser("runs", help="print the run ids, one per line")
    agents = argparse.ArgumentParser(add_help=False)
    agents.add_argument("--tmp", required=True, help="work folders and sessions; keep it out of the artifact")
    agents.add_argument("--cap", type=float, help="cost cap in USD; empty = the stage's own")
    agents.add_argument("--used", type=float, default=0.0, help="USD that earlier runs of the experiment used")
    agents.add_argument("--other-model", default=OTHER_MODEL)
    agents.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"), help="Claude's effort level")
    a = sub.add_parser("review", parents=[agents])
    a.add_argument("material")
    a.add_argument("--by", choices=("claude", "other"), required=True)
    a.add_argument("--out", required=True)
    a = sub.add_parser("talk", parents=[agents])
    a.add_argument("review_dir")
    a = sub.add_parser("stage", parents=[agents])
    a.add_argument("name", choices=("wrong", "right"))
    a.add_argument("materials")
    a.add_argument("--out", required=True)
    a.add_argument("--claude-only", action="store_true", help="only the one-way review by Claude")
    a = sub.add_parser("probe", parents=[agents])
    a.add_argument("--out", required=True)
    a = sub.add_parser("combine", parents=[agents])
    a.add_argument("materials")
    a.add_argument("reviews")
    a.add_argument("--out", required=True)
    a.add_argument("--skip", type=int, default=0, help="leave out the first N pairs, done by an earlier run")
    a.add_argument("--jobs", type=int, default=3)
    a = sub.add_parser("combine-summary")
    a.add_argument("dir")
    a.add_argument("reviews")
    a.add_argument("--grades", required=True)
    sub.add_parser("blind").add_argument("dir")
    a = sub.add_parser("summary")
    a.add_argument("dir")
    a.add_argument("--grades", help="folder with <stage>.csv, when the grades are not in DIR")
    args = p.parse_args(argv)
    if args.cmd == "runs":
        print("\n".join(RUNS))
        return 0
    try:
        if args.cmd == "material":
            return 0 if material(args.runs_dir, args.out) else 1
        if args.cmd == "blind":
            blind(args.dir)
            return 0
        if args.cmd == "summary":
            summary(args.dir, args.grades)
            return 0
        if args.cmd == "combine-summary":
            combine_summary(args.dir, args.reviews, args.grades)
            return 0
        name = args.name if args.cmd == "stage" else "combine" if args.cmd == "combine" else "probe"
        ctx = Ctx(args.tmp, stage_cap(name, args.cap, args.used), other_model=args.other_model,
                  effort=args.effort)
        if args.cmd == "review":
            return 0 if review(ctx, args.by, args.material, args.out)["status"] == "ok" else 1
        if args.cmd == "talk":
            return 0 if talk(ctx, args.review_dir)["status"] == "ok" else 1
        if args.cmd == "probe":
            return 0 if probe(ctx, args.out) else 1
        if args.cmd == "combine":
            todo = pairs(args.reviews, stage_materials(args.materials, "wrong") + stage_materials(args.materials, "right"))
            print("PAIRS %d" % len(todo))
            rows = combine(ctx, todo, args.out, args.skip, args.jobs)
            return 0 if rows and all(r["status"] == "ok" for r in rows) else 1
        rows = stage(ctx, stage_materials(args.materials, args.name), args.out,
                     ("claude",) if args.claude_only else ARMS)
        return 0 if all(r["status"] != "not-run" for r in rows) else 1
    except (TalkError, tdd_case.CaseError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
