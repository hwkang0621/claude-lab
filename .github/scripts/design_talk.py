#!/usr/bin/env python3
"""Design-talk experiment (SPEC-007): does a talk between two models fill in what a design left out?

  probe --out DIR --used USD              one self-written case through all three ways, to try the connection
  stage MATERIALS --rep 1|2 --out DIR     one round: the four stored designs that had a gap, each through
                                          `alone`, `merge` and `talk`. --only NAME runs just that design (again)
  blind DIR                               DIR/blind/: the final designs of every finished set under a random number,
                                          and an empty grades.csv
  summary DIR --grades FILE               the table, the totals and what SPEC-007 decides

A "set" is one design in one round. The other model writes its own design before it sees the stored one; `merge` and
`talk` share that design, so they differ only by the talk. The last step is the same in all three ways: a fresh Claude
session with the same words writes the final design, and only what it is given differs. If the other model does not
finish, no final design is paid for and the set does not count.

Agents, costs, token hiding and evidence marks come from review_talk.py. Standard library only; run with `python3 -I`.
"""
import argparse
import copy as copies
import csv
import json
import os
import random
import re
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_talk as rt  # noqa: E402
import tdd_case  # noqa: E402

TalkError = rt.TalkError
WAYS = ("alone", "merge", "talk")
REPS = (1, 2)
TOTAL_CAP = 6.0
PROBE_CAP = 0.5
SET_COST = 0.7  # start no set with less than this left for it
ROUND_TRIPS = 2
MAX_LINES = 120
READ = ("Read", "Grep", "Glob")
DOCS = ("00-task.md",)  # no diff.patch and no old review: the code is the one before the fix
# The stored designs that already held the later error (SPEC-007, first table).
RUNS = tuple(run for run, (_, expected) in rt.RUNS.items() if expected == "fail")

# ---- prompts: nothing here may hint at what the stored designs missed

FORMAT = """```
---
stage: design
status: ready            # or blocked, with the reason in the body
spec_files: [specs/<feature>.md]
criteria:
  - id: AREA-004
    change: kept          # added | changed | removed | kept
    test_hint: one line on how a test can check it
files: [src/file.c]      # files the fix will change
functions: [func_name]
new_functions: []        # functions the fix adds
build_command: make
test_command: make test
---
Cause: ...
Change: ...
Do not change: ...
```"""

TASK = """You work on the design for a fix. Other agents will write the tests and the code from the design alone, so everything
they need must be in it. The run folder is `.tdd/run`: `00-task.md` is the request. The requirements are in `specs/`. The
code in this folder is the code before the fix. You are read-only.
"""

WRITE = """Reply with the whole design file and nothing else, at most %d lines, in this format:

%s
""" % (MAX_LINES, FORMAT)

OWN = """%s
Read the request, every criterion in `specs/` and the code. Find the cause, decide the change, and check that a fix built
from your design would meet every criterion.

%s""" % (TASK, WRITE)

RULES = """Write each point under its own heading `### 1`, `### 2` and so on. Every point needs evidence: a place in the code as
`path/file.c:123`, or, for a fact outside this code, a line that starts with `outside:` and says what you rely on. Do not agree
out of politeness, and do not hold on to a point that turned out wrong: the other designer can be wrong, and so can you."""

ENDING = """End with a line `open: yes` if a point is still not settled between you, or `open: no`."""

FIRST_POINTS = """Another designer wrote a design for the same request without seeing yours. Compare it with your design, the criteria and
the code. Name what is wrong or missing in the other design, and what the other design made you see in your own.

%s

# The other design

%%s
""" % RULES

ANSWER = """%s
You wrote design 1 below. Another designer wrote design 2 without seeing yours, then read yours and made the points at the
end. A point marked %s gave no place in the code that exists. Check each point in the code and answer it: say whether
you accept it, and what changes in the design if you do. Then name, under further numbered headings, what is wrong or
missing in design 2.

%s

# Design 1 (yours)

%%s

# Design 2 (the other designer)

%%s

# The other designer's points

%%s
""" % (TASK, rt.NO_EVIDENCE, RULES)

REPLY = """The other designer answered. A point marked %s gave no place in the code that exists. Check in the code, then answer each
point about your design and say which of your points you still hold and which you take back.

%s
%s

%%s
""" % (rt.NO_EVIDENCE, RULES, ENDING)

ANSWER_AGAIN = """The other designer replied and something is still open. Settle what you can: answer each point that is still held.

%s

%%s
""" % RULES

# The last step. These words are the same in all three ways; only the material in the middle differs.
FINAL_HEAD = TASK + """
Below is what has been written about the design so far. Any of it can be wrong or incomplete.
"""
FINAL_TAIL = """
Check what you were given against the code for every criterion in `specs/`, then write the final design. Write it as one
design that stands alone: do not mention earlier designs, other designers or a discussion.

%s""" % WRITE

OUTSIDE = re.compile(r"^\W*outside:\W*\S", re.M | re.I)
OPEN = re.compile(r"^\W*open:\W*(yes|no)\b", re.M | re.I)


def final_prompt(first, other=None, said=()):
    parts = ["# Design 1\n\n%s" % first.strip()]
    if other is not None:
        parts.append("# Design 2\n\n%s" % other.strip())
    if said:
        parts.append("# What the two designers said to each other\n\n%s" % "\n\n".join(
            "## Designer %d\n\n%s" % (who, text.strip()) for who, text in said))
    return "%s\n%s\n%s" % (FINAL_HEAD, "\n\n".join(parts), FINAL_TAIL)


def clean_design(text):
    """The design file inside a reply: from its front matter on, without a fence around it. None when there is none."""
    m = re.search(r"^---[ \t]*\n(?:(?!---[ \t]*$).*\n)*?stage:[ \t]*design\b", text, re.M)
    if not m:
        return None
    body = text[m.start():].rstrip()
    fence = re.search(r"^(`{3,})[^\n`]*\n\s*\Z", text[:m.start()], re.M)
    if fence and body.endswith(fence.group(1)):
        body = body[:-len(fence.group(1))].rstrip()
    if len(re.findall(r"^---[ \t]*$", body, re.M)) < 2:
        return None
    return body + "\n"


# ---- one set

def build_base(material, dest):
    """The case's code before the fix, with its specs."""
    case = os.path.basename(os.path.abspath(material)).rsplit("-", 1)[0]
    tdd_case.prepare(os.path.join(rt.CASES, case), dest)


class Set:
    """One stored design in one round."""

    def __init__(self, ctx, material, rep, out):
        self.ctx, self.rep = ctx, rep
        self.name = os.path.basename(os.path.abspath(material))
        self.out = os.path.join(out, self.name, str(rep))
        self.first = rt.read_plain(os.path.join(material, "01-design.md")).decode("utf-8")
        self.work = rt.work_folder(ctx, material, os.path.join(ctx.tmp, "code"), DOCS)
        self.digest = rt.digest(self.work)
        self.turns, self.said, self.round_trips = [], [], 0

    def row(self, arm, **more):
        return dict({"name": self.name, "case": self.name.rsplit("-", 1)[0], "rep": self.rep, "arm": arm, "status": "fail",
                     "cost_usd": 0.0, "tokens": rt.new_tokens(), "seconds": 0, "error": None, "model": self.ctx.claude_model,
                     "other_model": self.ctx.other_model, "effort": self.ctx.effort,
                     "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, **more)

    def turn(self, folder, who, t):
        if t.get("stopped"):
            raise TalkError(t["stopped"])
        self.turns.append(t)
        rt.turn_of(self.ctx, os.path.join(self.out, folder), [None] * (len(self.turns) - 1), who, t)
        if t["error"]:
            raise TalkError(t["error"])
        return t

    def other(self, folder, prompt, session=None):
        t = self.turn(folder, "other", rt.ask_other(self.ctx, prompt, self.work, session))
        if session and t["session"] != session:
            raise TalkError("the other designer's session was not continued")
        return t

    def claude(self, folder, prompt, session=None):
        t = self.turn(folder, "claude", rt.ask_claude(self.ctx, prompt, self.work, READ, session))
        if session and t["session"] != session:
            raise TalkError("Claude's session was not continued")
        return t

    def tag(self, text):
        return rt.tag_answers(text, self.work, [], self.work, OUTSIDE)

    def own_design(self):
        """The other model's design, written before it is shown the stored one."""
        t = self.other("other", OWN)
        design = clean_design(t["text"])
        if design is None:
            raise TalkError("the other model wrote no design")
        self.ctx.save(os.path.join(self.out, "other"), "design.md", design)
        return design, t["session"]

    def talk(self, second, theirs):
        """At most ROUND_TRIPS times: the other designer's points, Claude's answers. Returns Claude's cost."""
        points = self.tag(self.other("talk", FIRST_POINTS % self.first, theirs)["text"])
        self.said.append((2, points))
        ours = None
        while True:
            t = self.claude("talk", ANSWER_AGAIN % points if ours else ANSWER % (self.first, second, points), ours)
            ours = t["session"]
            answers = self.tag(t["text"])
            self.said.append((1, answers))
            points = self.tag(self.other("talk", REPLY % answers, theirs)["text"])
            self.said.append((2, points))
            self.round_trips += 1
            marks = OPEN.findall(points)
            if self.round_trips >= ROUND_TRIPS or (marks and marks[-1].lower() == "no"):
                return self.ctx.costs.get(ours, 0.0)

    def final(self, way, prompt, extra):
        """A fresh Claude session writes the final design. EXTRA: what the way cost before this step."""
        start = len(self.turns)
        row = self.row(way, round_trips=self.round_trips if way == "talk" else 0)
        folder = os.path.join(self.out, way)
        try:
            t = self.claude(way, prompt)
            design = clean_design(t["text"])
            row.update(final_cost_usd=t["cost_usd"], cost_usd=round(t["cost_usd"] + extra["cost"], 4),
                       seconds=round(t["seconds"] + extra["seconds"], 1),
                       tokens=rt.add_tokens(extra["turns"] + self.turns[start:]))
            if design is None:
                raise TalkError("no design at the end")
            self.ctx.save(folder, "final.md", design)
            row.update(status="ok", lines=design.count("\n"))
        except TalkError as e:
            row["error"] = str(e)
        return rt.save_result(self.ctx, folder, row)

    def run(self):
        done = self.row("set")
        try:
            second, theirs = self.own_design()
            own = list(self.turns)
            talk_cost = self.talk(second, theirs)
            spoken = self.turns[len(own):]
            seconds = [sum(t["seconds"] for t in part) for part in (own, spoken)]
            none = {"cost": 0.0, "seconds": 0, "turns": []}
            for way, prompt, extra in (
                    ("alone", final_prompt(self.first), none),
                    ("merge", final_prompt(self.first, second), {"cost": 0.0, "seconds": seconds[0], "turns": own}),
                    ("talk", final_prompt(self.first, second, self.said),
                     {"cost": talk_cost, "seconds": sum(seconds), "turns": own + spoken})):
                row = self.final(way, prompt, extra)
                if row["status"] != "ok":
                    raise TalkError("%s: %s" % (way, row["error"]))
            if rt.digest(self.work) != self.digest:
                raise TalkError("the work folder changed")
            done["status"] = "ok"
        except TalkError as e:
            done["error"] = str(e)
        sessions = {t["session"] for t in self.turns}
        done.update(cost_usd=round(sum(self.ctx.costs.get(s, 0.0) for s in sessions), 4), round_trips=self.round_trips,
                    seconds=round(sum(t["seconds"] for t in self.turns), 1), tokens=rt.add_tokens(self.turns))
        return rt.save_result(self.ctx, self.out, done)


def stage(ctx, materials, rep, out, jobs=2):
    """One round. Starts no set that the money left may not finish, and none after the other model ran into its limit."""
    rows, lock, state = [], threading.Condition(), {"active": 0, "stop": False}

    def one(material):
        with lock:
            while state["active"] and not state["stop"] and ctx.left() < SET_COST * (state["active"] + 1):
                lock.wait()
            if state["stop"] or ctx.left() < SET_COST:
                print("SKIPPED %s rep=%s (%s)" % (os.path.basename(material), rep, "other model" if state["stop"] else "cost cap"))
                return
            state["active"] += 1
        try:
            own = copies.copy(ctx)  # the same money, but a folder and opencode sessions of its own
            own.tmp = os.path.join(ctx.tmp, "%s-%s" % (os.path.basename(os.path.abspath(material)), rep))
            os.makedirs(own.tmp, exist_ok=True)
            row = Set(own, material, rep, out).run()
            rows.append(row)
            if "limit" in str(row["error"]) and "opencode" in str(row["error"]):
                state["stop"] = True
        finally:
            with lock:
                state["active"] -= 1
                lock.notify_all()

    with ThreadPoolExecutor(jobs) as pool:
        for f in [pool.submit(one, m) for m in materials]:
            f.result()
    print("STAGE rep=%s cost=%.3f cap=%.2f sets=%d of %d" % (
        rep, ctx.spent(), ctx.cap, sum(r["status"] == "ok" for r in rows), len(materials)))
    return rows


def stage_materials(root, only=None):
    names = ["%s-%s" % (rt.RUNS[run][0], run) for run in RUNS]
    if only:
        if only not in names:
            raise TalkError("not one of the four designs: %s" % only)
        names = [only]
    missing = [n for n in names if not os.path.isfile(os.path.join(root, n, "01-design.md"))]
    if missing:
        raise TalkError("no material: %s" % ", ".join(missing))
    return [os.path.join(root, n) for n in names]


# ---- the probe

PROBE_DESIGN = """---
stage: design
status: ready
spec_files: [specs/mtu.md]
criteria:
  - id: MTU-001
    change: kept
    test_hint: existing tests
files: [src/mtu.c]
functions: [parse_mtu]
new_functions: []
build_command: make
test_command: make test
---
Cause: `strtol()` stops at the first character it cannot use.
Change: check the result of `strtol()`.
Do not change: the range check.
"""


def probe(ctx, out):
    """The self-written case through all three ways. Its designs and talk are short enough to print."""
    d = os.path.join(ctx.tmp, "material", "mtu-trailing-chars-probe")
    os.makedirs(d)
    with open(os.path.join(rt.CASES, "mtu-trailing-chars", "prompt.md"), encoding="utf-8") as f:
        task = "---\nspec_dir: specs/\n---\n" + f.read()
    for name, text in (("00-task.md", task), ("01-design.md", PROBE_DESIGN)):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)
    s = Set(ctx, d, 1, out)
    row = s.run()
    for path, _, files in sorted(os.walk(s.out)):
        for name in sorted(files):
            if name.endswith(".md"):
                with open(os.path.join(path, name), encoding="utf-8") as f:
                    print("::group::%s\n%s\n::endgroup::" % (os.path.relpath(os.path.join(path, name), s.out), f.read()))
    checks = {"all three ways finished": row["status"] == "ok", "at least one round trip": s.round_trips >= 1,
              "only read tools were used": all(str(x).split(":")[0].lower() in rt.READ_TOOLS or not str(x).endswith("completed")
                                               for t in s.turns for x in t["tools"] if ":" in str(x))}
    for k, v in checks.items():
        print("CHECK %s %s" % (k, "ok" if v else "BAD"))
    print("STAGE cost=%.3f cap=%.2f" % (ctx.spent(), ctx.cap))
    return all(checks.values())


# ---- grading

GRADES = ("id", "filled", "wrong", "note")


def sets(root):
    """{(name, rep): {arm: (path, row)}}. When a set was run again, the finished one counts."""
    found = {}
    for path, row in rt.results(root):
        if row["arm"] == "set":
            key = (row["name"], row["rep"])
            if key in found and found[key]["set"][1]["status"] == "ok":
                if row["status"] == "ok":
                    raise TalkError("finished twice: %s rep %s" % key)
                continue
            found[key] = {"set": (path, row)}
    for key, arms in found.items():
        for way in WAYS:
            file = os.path.join(arms["set"][0], way, "result.json")
            if os.path.isfile(file):
                with open(file, encoding="utf-8") as f:
                    arms[way] = (os.path.dirname(file), json.load(f))
    return found


def blind(root, again=False):
    folder = os.path.join(root, "blind")
    if os.path.exists(folder):
        raise TalkError("already there, and it may hold grades: %s" % folder)
    done = [arms[way] for arms in sets(root).values() if arms["set"][1]["status"] == "ok" for way in WAYS]
    random.shuffle(done)
    os.makedirs(folder)
    key = {}
    for n, (path, row) in enumerate(done, 1):
        # The round (and "b" for a set run again) is part of the number, so that all sheets fit in one file.
        name = "%d%s%02d" % (row["rep"], "b" if again else "", n)
        key[name] = {k: row[k] for k in ("name", "rep", "arm")}
        with open(os.path.join(path, "final.md"), encoding="utf-8") as f:
            text = rt.MODEL_NAMES.sub("[model]", f.read())
        with open(os.path.join(folder, name + ".md"), "w", encoding="utf-8") as f:
            f.write("# %s: %s\n\n%s" % (name, row["case"], text))
    with open(os.path.join(folder, "key.json"), "w", encoding="utf-8") as f:
        json.dump(key, f, indent=2)
    with open(os.path.join(folder, "grades.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(GRADES)
        w.writerows([name, "", "", ""] for name in key)
    print("BLIND designs=%d folder=%s" % (len(done), folder))
    return len(done)


def read_grades(root, sheet):
    """{(name, rep, way): {filled, wrong}} from SHEET, with the names from every blind/key.json under ROOT."""
    key = {}
    for path, _, files in os.walk(root):
        if os.path.basename(path) == "blind" and "key.json" in files:
            with open(os.path.join(path, "key.json"), encoding="utf-8") as f:
                for k, v in json.load(f).items():
                    if k in key:
                        raise TalkError("two designs with the number %s" % k)
                    key[k] = v
    out = {}
    with open(sheet, encoding="utf-8", newline="") as f:
        for g in csv.DictReader(f):
            if g["filled"] in ("y", "n"):
                k = key.get(g["id"])
                if k is None:
                    raise TalkError("no design has the number %s" % g["id"])
                out[(k["name"], k["rep"], k["arm"])] = {"filled": g["filled"] == "y", "wrong": int(g["wrong"] or 0)}
    return out


def measure(found, grades):
    done = {k: v for k, v in found.items() if v["set"][1]["status"] == "ok"}
    m = {"rounds": len({r for _, r in found}), "finished": len(done), "graded": all((n, r, w) in grades for n, r in done for w in WAYS)}
    for way in WAYS:
        marks = [grades[(n, r, way)] for n, r in done if (n, r, way) in grades]
        m[way] = {"filled": sum(g["filled"] for g in marks), "wrong": sum(g["wrong"] for g in marks),
                  "cost": round(sum(v[way][1]["cost_usd"] for v in done.values()), 4)}
    return m


def decide(m):
    """SPEC-007 "\ud310\ub2e8 \uae30\uc900": the first row that fits."""
    if m["rounds"] < len(REPS) or not m["graded"]:
        return "incomplete"
    if m["finished"] < 6:
        return "no-conclusion"
    alone, merge, talk = (m[w] for w in WAYS)
    if (talk["filled"] >= merge["filled"] + 2 and talk["wrong"] <= merge["wrong"]
            and talk["cost"] - merge["cost"] <= 0.30 * m["finished"] + 1e-9):
        return "talk"
    if merge["filled"] >= alone["filled"] + 2 and merge["wrong"] <= alone["wrong"]:
        return "merge"
    return "stop"


def summary(root, sheet=None):
    found = sets(root)
    grades = read_grades(root, sheet) if sheet else {}
    print("| design | rep | way | status | filled/wrong | round trips | Claude cost | seconds | lines |")
    print("|---|---|---|---|---|---|---|---|---|")
    for (name, rep), arms in sorted(found.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        for arm in ("set",) + WAYS:
            if arm in arms:
                r = arms[arm][1]
                g = grades.get((name, rep, arm))
                print("| %s | %s | %s | %s%s | %s | %s | $%.2f | %.0f | %s |" % (
                    name, rep, arm, r["status"], ": " + r["error"] if r.get("error") else "",
                    "%s/%d" % ("y" if g["filled"] else "n", g["wrong"]) if g else "", r.get("round_trips", ""),
                    r["cost_usd"], r["seconds"], r.get("lines", "")))
    m = measure(found, grades)
    print("\nClaude cost: $%.2f" % sum(r["cost_usd"] for _, r in rt.results(root) if r["arm"] == "set"))
    # A set the cost cap kept from starting has no result; it counts as not finished.
    print("sets: finished=%d of %d" % (m["finished"], len(RUNS) * len(REPS)))
    for way in WAYS:
        print("%s: %s" % (way, " ".join("%s=%s" % kv for kv in m[way].items())))
    print("DECISION %s" % decide(m))
    return m


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    agents = argparse.ArgumentParser(add_help=False)
    agents.add_argument("--tmp", required=True, help="work folders and sessions; keep it out of the artifact")
    agents.add_argument("--out", required=True)
    agents.add_argument("--used", type=float, required=True, help="USD that earlier runs of the experiment used, probes included")
    agents.add_argument("--other-model", default=rt.OTHER_MODEL)
    sub.add_parser("probe", parents=[agents])
    a = sub.add_parser("stage", parents=[agents])
    a.add_argument("materials")
    a.add_argument("--rep", type=int, choices=REPS, required=True)
    a.add_argument("--only", help="run one design, to repeat a set that a limit or a lost connection ended")
    a.add_argument("--jobs", type=int, default=2)
    a = sub.add_parser("blind")
    a.add_argument("dir")
    a.add_argument("--again", action="store_true", help="for a run with --only")
    a = sub.add_parser("summary")
    a.add_argument("dir")
    a.add_argument("--grades")
    args = p.parse_args(argv)
    try:
        if args.cmd == "blind":
            blind(args.dir, args.again)
            return 0
        if args.cmd == "summary":
            summary(args.dir, args.grades)
            return 0
        if args.used < 0:
            raise TalkError("--used cannot be negative")
        cap = TOTAL_CAP - args.used
        ctx = rt.Ctx(args.tmp, min(cap, PROBE_CAP) if args.cmd == "probe" else cap, build=build_base,
                     other_model=args.other_model, effort="high")
        if args.cmd == "probe":
            return 0 if probe(ctx, args.out) else 1
        todo = stage_materials(args.materials, args.only)
        rows = stage(ctx, todo, args.rep, args.out, args.jobs)
        return 0 if len(rows) == len(todo) and all(r["status"] == "ok" for r in rows) else 1
    except (TalkError, tdd_case.CaseError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
