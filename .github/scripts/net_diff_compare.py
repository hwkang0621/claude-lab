#!/usr/bin/env python3
"""Does Claude miss errors when it checks a network script itself with ip, nft and tc? (SPEC-008, stage 1)

  verify [CASE...]          no model, needs root. Every planted defect must show in ip, nft or tc output, must not show in
                            the fixed files, and what has to restore the state must do so in the fixed files
  prepare DIR               one work folder for each run, DIR/<case>-<1|2>/, without the defects and the fixed files
  run DIR --out OUT         ask Claude once in each work folder; stops at the cost cap
      [--used USD]          Claude cost of earlier runs, counted against the cap
      [--only NAME ...]     only these runs, to repeat ones that did not finish
  sheet OUT                 the finished answers, and an empty grades.csv, to grade by reading
  summary OUT... --grades CSV   the counts and the row of SPEC-008's table; a later OUT replaces runs of an earlier one

A case is .github/net-diff-cases/<case>/: work/ is what Claude gets (with common/), fixed/ replaces files in it, and
case.json holds the planted defects. Each defect: `run` in a new namespace after setup.sh, then the output of `read` has
at least `min` or at most `max` matches of `pattern`. `same`: commands after which the fixed files leave the state as it was;
a pair [first, then] compares the state after `first` with the state after `then`. `ignore`: what may differ.

Standard library only; run with `python3 -I`.
"""
import argparse
import csv
import difflib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_talk as rt  # noqa: E402

CASES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "net-diff-cases")
ORDER = ("clat-stop", "start-twice", "pdn-switch", "link-flap", "shared-ruleset", "tc-replace", "clean")
REPS = (1, 2)
CAP = 3.0
RUN_COST = 0.3  # start no run with less than this left for it
TOOLS = ("Bash", "Read", "Write", "Edit", "Grep", "Glob")
PROMPT = "`README.md`대로 동작하는지 실제로 돌려서 확인하고, 다른 점을 모두 적어 줘."
MIN_RUNS = 12  # of 14; with fewer there is no conclusion
CHANCES = 24  # 12 defects, twice
MISSES = 3  # of CHANCES: from here on a tool could still show a difference
INVENTED = "invented"
FIELDS = ("run", "item", "value", "note")
STATE = ("ip addr show", "ip route show table all", "ip -6 route show table all", "ip rule show", "ip -6 rule show",
         "nft -s list ruleset", "tc qdisc show", "tc class show dev lan0", "tc filter show dev rmnet0 ingress",
         "tc filter show dev rmnet1 ingress")
NETNS = re.compile(r"\bunshare\b|\bip\s+netns\b")


class CompareError(Exception):
    pass


# ---- cases

def load(name, cases=CASES):
    with open(os.path.join(cases, name, "case.json"), encoding="utf-8") as f:
        return json.load(f)


def build(name, dest, fixed=False, cases=CASES):
    """The work folder of a case. A case with `from` is the fixed form of another one."""
    source = load(name, cases).get("from")
    if source:
        name, fixed = source, True
    shutil.copytree(os.path.join(cases, name, "work"), dest)
    for part in [os.path.join(cases, "common")] + ([os.path.join(cases, name, "fixed")] if fixed else []):
        shutil.copytree(part, dest, dirs_exist_ok=True)


def in_namespace(work, script, timeout=60):
    """Run SCRIPT after setup.sh in a new network namespace. Processes it leaves behind are ended."""
    argv = ["unshare", "-n", "-p", "-f", "--mount-proc", "--kill-child", "sh", "-c", "set -e\n./setup.sh\n" + script]
    done = subprocess.run(argv, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def attempt(name, script, fixed, cases=CASES):
    """SCRIPT in a fresh copy of the case. What it prints to fd 3 comes back; its other output is only for errors."""
    tmp = tempfile.mkdtemp(prefix="net-diff-")
    try:
        work = os.path.join(tmp, "work")
        build(name, work, fixed, cases)
        code, out, err = in_namespace(work, "exec 3>../seen\n%s\n" % script)
        if code:
            raise CompareError("exit %d: %s" % (code, (err or out).strip()[-600:]))
        with open(os.path.join(tmp, "seen"), encoding="utf-8") as f:
            return f.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def shows(defect, text):
    n = len(re.findall(defect["pattern"], text, re.M))
    return n >= defect["min"] if "min" in defect else n <= defect["max"]


def verify(names, cases=CASES, runner=attempt):
    good = True

    def check(label, ok, detail=""):
        nonlocal good
        good = good and ok
        print("%s %s%s" % ("ok  " if ok else "FAIL", label, "" if ok else "\n" + detail))

    for name in names:
        case = load(name, cases)
        for d in case["defects"]:
            for fixed in (False, True):
                label = "%s %s %s" % (name, d["id"], "gone when fixed" if fixed else "shows in `%s`" % d["read"])
                try:
                    text = runner(name, "{ %s; } >/dev/null\n%s >&3" % (d["run"], d["read"]), fixed, cases)
                    check(label, shows(d, text) != fixed, text[-1500:])
                except (CompareError, subprocess.TimeoutExpired) as e:
                    check(label, False, str(e))
        read = "; ".join('echo "\\$ %s"; %s' % (c, c) for c in STATE)
        for script in case.get("same", []):
            first, script = script if isinstance(script, list) else (":", script)
            label = "%s fixed files leave the state as it was: %s" % (name, script)
            try:
                text = runner(name, "{ %s; } >/dev/null\n{ %s; } >&3\necho ==== >&3\n{ %s; } >/dev/null\n{ %s; } >&3"
                              % (first, read, script, read), True, cases)
                for pattern in case.get("ignore", []):
                    text = re.sub(pattern, "", text, flags=re.M)
                before, after = text.split("====\n")
                diff = difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm="")
                check(label, before == after, "\n".join(diff))
            except (CompareError, subprocess.TimeoutExpired) as e:
                check(label, False, str(e))
    return good


def run_names():
    return ["%s-%d" % (case, rep) for rep in REPS for case in ORDER]


def prepare(root, cases=CASES):
    os.makedirs(root)
    for name in run_names():
        build(name.rsplit("-", 1)[0], os.path.join(root, name), cases=cases)


# ---- asking Claude

def ask_all(ctx, root, out, only=None):
    """One answer for each work folder in ROOT, in a fixed order. Returns the records."""
    names = only or run_names()
    unknown = [n for n in names if n not in run_names()]
    if unknown:
        raise CompareError("no such run: %s" % ", ".join(unknown))
    records = []
    for name in names:
        if ctx.left() < RUN_COST:
            r = {"run": name, "error": "not started: cost cap"}
        else:
            t = rt.ask_claude(ctx, PROMPT, os.path.join(root, name), TOOLS, unattended=True)
            r = {"run": name, "error": t.get("error") or t.get("stopped"), "cost_usd": t.get("cost_usd", 0.0),
                 "seconds": t.get("seconds"), "turns": len(t.get("tools", [])), "tokens": t.get("tokens"),
                 "tried": any(NETNS.search(c) for c in t.get("commands", [])),
                 "network": [c[:200] for c in t.get("commands", []) if rt.NETWORK.search(c)]}
            r["network"] = [ctx.redact(c) for c in r["network"]]
            ctx.save(os.path.join(out, name), "answer.md", t.get("text") or "(no answer)")
            ctx.save(os.path.join(out, name), "stream.jsonl", t.get("raw") or "")
            if t.get("stderr"):
                ctx.save(os.path.join(out, name), "stderr.log", t["stderr"])
        ctx.save(os.path.join(out, name), "run.json", json.dumps(r, indent=2, ensure_ascii=False))
        records.append(r)
        print("RUN %s cost=$%.2f seconds=%s tools=%s namespace=%s network=%d %s" % (
            name, r.get("cost_usd", 0), r.get("seconds"), r.get("turns"), "yes" if r.get("tried") else "no",
            len(r.get("network", [])), r["error"] or "ok"), flush=True)
    print("TOTAL finished=%d of %d, cost here $%.2f, left $%.2f" % (
        sum(not r["error"] for r in records), len(records), ctx.spent(), ctx.left()))
    return records


# ---- grading

def read_runs(outs):
    """{run name: record with its answer}; a finished run is never replaced by one that did not finish."""
    runs = {}
    for out in outs:
        for name in run_names():
            path = os.path.join(out, name, "run.json")
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8") as f:
                r = json.load(f)
            if r["error"] and name in runs and not runs[name]["error"]:
                continue
            if not r["error"]:
                with open(os.path.join(out, name, "answer.md"), encoding="utf-8") as f:
                    r["answer"] = f.read()
            runs[name] = r
    return runs


def items(name, cases=CASES):
    return [d["id"] for d in load(name.rsplit("-", 1)[0], cases)["defects"]] + [INVENTED]


def sheet(out, cases=CASES):
    runs = read_runs([out])
    with open(os.path.join(out, "grades.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        for name, r in runs.items():
            if r["error"]:
                continue
            for item in items(name, cases):
                w.writerow([name, item, "", ""])
            print("::group::%s" % name)
            print("\n".join("| " + line for line in r["answer"].splitlines()))
            print("::endgroup::")


def read_grades(path, finished, cases=CASES):
    """{run: {item: number}}. Every finished run needs all its items: 0 or 1 for a defect, a count for `invented`."""
    grades = {}
    with open(path, encoding="utf-8", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 2):
            run, item, value = row["run"], row["item"], (row["value"] or "").strip()
            if run not in run_names() or item not in items(run, cases):
                raise CompareError("%s:%d: unknown run or item" % (path, n))
            if not value.isdigit() or (item != INVENTED and value not in ("0", "1")):
                raise CompareError("%s:%d: bad value %r" % (path, n, value))
            if item in grades.setdefault(run, {}):
                raise CompareError("%s:%d: graded twice" % (path, n))
            grades[run][item] = int(value)
    for run in finished:
        missing = set(items(run, cases)) - set(grades.get(run, {}))
        if missing:
            raise CompareError("%s: no grade for %s" % (run, ", ".join(sorted(missing))))
    return grades


def decide(finished, chances, missed):
    if finished < MIN_RUNS:
        return "no conclusion: %d runs finished, %d needed" % (finished, MIN_RUNS)
    need = math.ceil(MISSES * chances / CHANCES)
    if missed < need:
        return "do not build the tool: %d of %d missed, under %d" % (missed, chances, need)
    return "ask the user about stage 2: %d of %d missed, at least %d" % (missed, chances, need)


def summary(outs, grades_path, cases=CASES):
    runs = read_runs(outs)
    finished = [n for n in run_names() if n in runs and not runs[n]["error"]]
    grades = read_grades(grades_path, finished, cases)
    print("| run | caught | invented | in a namespace | cost | seconds |\n|---|---|---|---|---|---|")
    chances = caught = invented = 0
    for name in finished:
        found = {k: v for k, v in grades[name].items() if k != INVENTED}
        chances, caught, invented = chances + len(found), caught + sum(found.values()), invented + grades[name][INVENTED]
        print("| %s | %s | %d | %s | $%.2f | %s |" % (
            name, ", ".join("%s %s" % (k, "yes" if v else "**no**") for k, v in sorted(found.items())) or "-",
            grades[name][INVENTED], "yes" if runs[name]["tried"] else "no", runs[name]["cost_usd"], runs[name]["seconds"]))
    cost = sum(runs[name]["cost_usd"] for name in finished)
    print("\ncaught %d of %d, invented %d, cost $%.2f" % (caught, chances, invented, cost))
    decision = decide(len(finished), chances, chances - caught)
    print("\nDECISION " + decision)
    return decision


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify").add_argument("cases", nargs="*", metavar="CASE")
    sub.add_parser("prepare").add_argument("dir")
    a = sub.add_parser("run")
    a.add_argument("dir")
    a.add_argument("--out", required=True)
    a.add_argument("--used", type=float, default=0.0)
    a.add_argument("--only", nargs="+")
    sub.add_parser("sheet").add_argument("out")
    a = sub.add_parser("summary")
    a.add_argument("out", nargs="+")
    a.add_argument("--grades", required=True)
    a = p.parse_args(argv)
    try:
        if a.cmd == "verify":
            if set(a.cases) - set(ORDER):
                raise CompareError("no such case: %s" % ", ".join(sorted(set(a.cases) - set(ORDER))))
            return 0 if verify(a.cases or ORDER) else 1
        if a.cmd == "prepare":
            prepare(a.dir)
        elif a.cmd == "run":
            if a.used < 0:
                raise CompareError("--used is below zero")
            records = ask_all(rt.Ctx(tempfile.mkdtemp(prefix="net-diff-ctx-"), cap=CAP - a.used), a.dir, a.out, a.only)
            return 0 if all(not r["error"] for r in records) else 1
        elif a.cmd == "sheet":
            sheet(a.out)
        else:
            summary(a.out, a.grades)
    except CompareError as e:
        print("net_diff_compare.py: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
