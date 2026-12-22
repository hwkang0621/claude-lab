#!/usr/bin/env python3
"""Compare selinux-tools and yocto-tools with plain Claude on large logs (SPEC-003, "큰 로그").

Cases: plugins/<plugin>/compare/cases.json. Each one puts a log of thousands of lines into an empty work
folder and asks the same thing twice:
  on   Bash, Read, Skill and the one plugin
  off  Bash and Read, so grep, sort, uniq and awk

Commands:
  fetch LOGS                 real logs from the public repositories in SOURCES at a pinned commit (never
                             kept in this repository), and the made-up ones from make_logs.py
  check LOGS                 no Claude: every expected answer is in its log, and the graders give full marks
                             to the sample answer and less to the wrong one
  run LOGS OUT --runs N ...  real `claude -p` runs, one after another, stopped at --total-budget; writes
                             OUT/results.jsonl, OUT/<run>.jsonl traces and the answer files
  report OUT                 tables and the SPEC-003 verdict per plugin

Scores are the share of the expected items that are right, lowered by wrong extra ones, from 0 to 1.
Patterns can misjudge free text, so `run` prints every answer for reading by hand. Standard library only
(plus checkmodule for one case); run with `python3 -I`.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUGINS = ("selinux-tools", "yocto-tools")
ARMS = ("on", "off")
MODEL = "claude-sonnet-5-5"
RUN_BUDGET = 1.0
SOURCES = {
    "sepolgen": ("https://github.com/SELinuxProject/selinux", "1a242016414838d56dc7a865e7a563a51ddcc9d3"),
    "oe-build-time": ("https://github.com/shr-project/test-oe-build-time", "24bca3a1af6af35447f2d6c738cbe9a17d87e663"),
}
# SPEC-003 "큰 로그", set before any run.
KEEP_SCORE, KEEP_SAVING, BORDER_SCORE, BORDER_SAVING = 0.10, 0.15, 0.05, 0.10


def load_cases():
    cases = []
    for plugin in PLUGINS:
        with open(os.path.join(ROOT, "plugins", plugin, "compare", "cases.json"), encoding="utf-8") as f:
            cases += [dict(c, plugin=plugin) for c in json.load(f)["cases"]]
    return cases


def log_path(logs, case):
    return os.path.join(logs, case["id"] + ".log")


# ------------------------------------------------------------------ what a log says (independent of the plugins)

DENIED_RE = re.compile(r"avc:\s+denied\s+\{([^}]*)\}")
CONTEXT_RE = r"\b%s=[^:\s]+:[^:\s]+:([^:\s]+)"


def denials(path, domain):
    """{(target type, class, permission)} denied to a domain."""
    out = set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = DENIED_RE.search(line)
            if not m:
                continue
            s, t = (re.search(CONTEXT_RE % k, line) for k in ("scontext", "tcontext"))
            c = re.search(r"\btclass=(\w+)", line)
            if s and t and c and s.group(1) == domain:
                out.update((t.group(1), c.group(1), p) for p in m.group(1).split())
    return out


# ------------------------------------------------------------------ grading

def overlap(answer, truth):
    """Shared items over all items: misses and wrong extras both lower it."""
    return len(answer & truth) / len(answer | truth) if answer | truth else 0.0


def lines_of(text):
    return [x.strip() for x in text.splitlines() if x.strip() and not x.strip().startswith(("#", "```"))]


def grade_denials(text, truth):
    got = set()
    for line in lines_of(text):
        words = re.split(r"[\s,:{}|`]+", line.strip("-* `"))
        words = [w for w in words if w]
        if len(words) >= 3:
            target = "rhgb_t" if words[0] == "self" else words[0]
            got.update((target, words[1], p) for p in words[2:])
    return overlap(got, truth), notes(got, truth)


def notes(got, truth):
    show = lambda items: ", ".join(":".join(i) if isinstance(i, tuple) else i for i in sorted(items)[:8])
    return "%d of %d right%s%s" % (len(got & truth), len(truth),
                                   "; missing " + show(truth - got) if truth - got else "",
                                   "; extra " + show(got - truth) if got - truth else "")


ALLOW_RE = re.compile(r"\ballow\s+(\{[^}]*\}|[\w-]+)\s+(\{[^}]*\}|[\w-]+)\s*:\s*(\{[^}]*\}|\w+)\s+(\{[^}]*\}|\w+)\s*;")


def allowed(text, domain):
    """{(target, class, permission)} a module allows the domain."""
    names = lambda g: g.strip("{} \t\n").split()
    out = set()
    for src, tgt, cls, perms in ALLOW_RE.findall(re.sub(r"#.*", "", text)):
        if domain in names(src):
            out.update((domain if t == "self" else t, c, p) for t in names(tgt) for c in names(cls) for p in names(perms))
    return out


def compiles(text):
    """Whether checkmodule accepts the module; None when it is not installed."""
    if not shutil.which("checkmodule"):
        return None
    with tempfile.TemporaryDirectory() as d:
        te = os.path.join(d, "module.te")
        # checkmodule wants the output file named after the module.
        name = re.search(r"^\s*module\s+([\w.-]+)", text, re.M)
        with open(te, "w", encoding="utf-8") as f:
            f.write(text)
        p = subprocess.run(["checkmodule", "-M", "-m", "-o",
                            os.path.join(d, (name.group(1) if name else "x") + ".mod"), te],
                           capture_output=True, text=True)
        return p.returncode == 0


def grade_module(text, truth, domain):
    got = allowed(text, domain)
    ok = compiles(text)
    # A module that does not compile is worth half of what it covers.
    return overlap(got, truth) * (0.5 if ok is False else 1.0), "compiles=%s; %s" % (ok, notes(got, truth))


def grade_items(text, expect, match):
    """One line per item: expected items some line gets right, over expected items plus lines about nothing expected."""
    lines = lines_of(text)
    right = [e for e in expect if any(match(e, x) == "right" for x in lines)]
    extra = [x for x in lines if all(match(e, x) == "no" for e in expect)]
    missing = [e.get("name") or "%s %s" % (e["recipe"], e["task"]) for e in expect if e not in right]
    score = len(right) / (len(expect) + len(extra))
    return score, "%d of %d right%s%s" % (len(right), len(expect), "; missing " + ", ".join(missing) if missing else "",
                                          "; extra: " + " / ".join(x[:80] for x in extra) if extra else "")


def match_line(e, line):
    """right: all patterns; about: the first one only, so the line is about this item but not right."""
    hits = [bool(re.search(p, line, re.I)) for p in e["all"]]
    return "right" if all(hits) else "about" if hits[0] else "no"


def match_task(e, line):
    cells = [c.strip(" `*") for c in re.split(r"\t|\s*\|\s*|<탭>", line.strip("|")) if c.strip()]
    if len(cells) < 3:
        cells = line.split(None, 2)
    if len(cells) < 3:
        return "no"
    if re.fullmatch(r"recipe", cells[0], re.I) or set(line) <= set("|-: "):
        return "about"      # a heading is not a wrong answer
    if not re.fullmatch(r"(?:%s)(?:[-_]v?\d.*)?" % e["recipe"], cells[0]):
        return "no"
    if cells[1].replace("do_", "") != e["task"].replace("do_", ""):
        return "no"
    return "right" if re.search(e["cause"], " ".join(cells[2:]), re.I) else "about"


def grade(case, text, logs):
    g = case["grade"]
    kind = g["kind"]
    if not text.strip():
        return 0.0, "no answer"
    if kind == "denials":
        return grade_denials(text, denials(log_path(logs, case), g["domain"]))
    if kind == "module":
        return grade_module(text, denials(log_path(logs, case), g["domain"]), g["domain"])
    if kind == "paths":
        with open(os.path.join(logs, g["truth"]), encoding="utf-8") as f:
            truth = set(lines_of(f.read()))
        got = {x.strip("-*`\"' ").rstrip("/") for x in lines_of(text)}
        return overlap(got, truth), notes(got, truth)
    if kind == "lines":
        return grade_items(text, g["expect"], match_line)
    if kind == "tasks":
        return grade_items(text, g["expect"], match_task)
    hit = [p["name"] for p in g["points"] if re.search(p["any"], text, re.I)]
    miss = [p["name"] for p in g["points"] if p["name"] not in hit]
    return len(hit) / len(g["points"]), "%d of %d right%s" % (len(hit), len(g["points"]),
                                                             "; missing " + ", ".join(miss) if miss else "")


# ------------------------------------------------------------------ logs

def fetch(logs):
    os.makedirs(logs, exist_ok=True)
    cases = load_cases()
    made = os.path.join(ROOT, "plugins", "selinux-tools", "compare", "make_logs.py")
    subprocess.run([sys.executable, "-I", made, logs], check=True)
    for name, (url, commit) in SOURCES.items():
        wanted = [c for c in cases if c["log"].get("source") == name]
        with tempfile.TemporaryDirectory() as d:
            git = lambda *a: subprocess.run(["git", "-C", d, *a], check=True)
            git("init", "-q")
            git("fetch", "-q", "--depth", "1", "--filter=blob:none", url, commit)
            git("config", "remote.origin.url", url)
            git("config", "remote.origin.promisor", "true")
            git("config", "remote.origin.partialclonefilter", "blob:none")
            for c in wanted:
                with open(log_path(logs, c), "wb") as f:
                    subprocess.run(["git", "-C", d, "show", "%s:%s" % (commit, c["log"]["path"])], check=True, stdout=f)
    for c in cases:
        if "generated" in c["log"]:
            os.replace(os.path.join(logs, c["log"]["generated"]), log_path(logs, c))
            continue
        with open(log_path(logs, c), "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != c["log"]["sha256"]:
                raise SystemExit("%s: the fetched log is not the one the answers were checked against" % c["id"])
    print("FETCHED %d logs" % len(cases))


def sample(case, logs, wrong):
    """The sample answers: written in cases.json, or built from the log for the counted cases."""
    if "good" in case:
        return case["wrong" if wrong else "good"]
    g = case["grade"]
    if g["kind"] == "paths":
        with open(os.path.join(logs, g["truth"]), encoding="utf-8") as f:
            paths = lines_of(f.read())
        return "\n".join(paths[:5] if wrong else paths)
    groups = {}
    for t, c, p in sorted(denials(log_path(logs, case), g["domain"])):
        groups.setdefault((t, c), []).append(p)
    if wrong:
        groups = dict(list(groups.items())[: len(groups) // 2])
    if g["kind"] == "denials":
        return "\n".join("%s %s %s" % (t, c, " ".join(p)) for (t, c), p in groups.items())
    classes = {}
    for (_, c), p in groups.items():
        classes.setdefault(c, set()).update(p)
    types = sorted({t for t, _ in groups} | {g["domain"]})
    return "module sample 1.0;\nrequire {\n%s%s}\n%s" % (
        "".join("  type %s;\n" % t for t in types),
        "".join("  class %s { %s };\n" % (c, " ".join(sorted(p))) for c, p in classes.items()),
        "".join("allow %s %s:%s { %s };\n" % (g["domain"], "self" if t == g["domain"] else t, c, " ".join(p))
                for (t, c), p in groups.items()))


def check(logs):
    ok = True
    print("| case | plugin | log | size | sample answer | wrong answer |")
    print("|---|---|---|---|---|---|")
    for c in load_cases():
        good, good_note = grade(c, sample(c, logs, False), logs)
        bad, _ = grade(c, sample(c, logs, True), logs)
        path = log_path(logs, c)
        with open(path, "rb") as f:
            lines = sum(1 for _ in f)
        print("| %s | %s | %s | %d lines, %.1f MB | %.2f | %.2f |" % (
            c["id"], c["plugin"], "made" if "generated" in c["log"] else "real", lines, os.path.getsize(path) / 1e6, good, bad))
        if good != 1.0 or bad > 0.7:
            ok = False
            print("PROBLEM %s: the grader gives %.2f to the sample answer (%s) and %.2f to the wrong one"
                  % (c["id"], good, good_note, bad))
    print("CHECK %s" % ("ok" if ok else "BAD"))
    return ok


# ------------------------------------------------------------------ runs

def command(case, arm, model=MODEL):
    cmd = ["claude", "-p", case["request"], "--model", model, "--max-budget-usd", str(RUN_BUDGET),
           "--no-session-persistence", "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions"]
    if arm == "off":
        return cmd + ["--tools", "Bash,Read"]
    return cmd + ["--tools", "Bash,Read,Skill", "--plugin-dir", os.path.join(ROOT, "plugins", case["plugin"])]


def read_trace(lines):
    out = {"cost": 0.0, "turns": 0, "tokens": 0, "text": "", "end": "no result", "calls": []}
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        message = ev.get("message")
        if ev.get("type") == "assistant" and isinstance(message, dict):
            for b in message.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    out["calls"].append((b.get("name", "?"), b.get("input") or {}))
        elif ev.get("type") == "result":
            out["cost"] = float(ev.get("total_cost_usd") or 0)
            out["turns"] = int(ev.get("num_turns") or 0)
            out["end"] = ev.get("subtype", "")
            out["text"] = ev["result"] if isinstance(ev.get("result"), str) else ""
            out["tokens"] = sum(int(u.get(k) or 0) for u in (ev.get("modelUsage") or {}).values()
                                for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"))
    return out


def what_ran(calls):
    """(plugin script used, looked outside the work folder or online, one line for the log)"""
    texts = [" ".join(str(i.get("command") or i.get("file_path") or i.get("skill") or i).split()) for _, i in calls]
    script = any(re.search(r"(avc_parse|bb_log_scan)\.py", t) for t in texts)
    outside = any(re.search(r"compare/|cases\.json|\bcurl\b|\bwget\b|git clone|https?://", t) for t in texts)
    return script, outside, " > ".join("%s(%s)" % (n, t[:140]) for (n, _), t in zip(calls, texts)) or "(no tools)"


def plan(cases, first, runs):
    """(case, arm, repeat), the arm that goes first alternating so neither always gets the warm cache."""
    for r in range(first, first + runs):
        for n, c in enumerate(cases):
            for arm in ARMS if (n + r) % 2 else ARMS[::-1]:
                yield c, arm, r


def run(logs, out, runs, first, plugins, only, total_budget):
    cases = [c for c in load_cases() if c["plugin"] in plugins and (not only or c["id"] in only)]
    if not cases or set(only) - {c["id"] for c in cases}:
        raise SystemExit("unknown case in --only")
    os.makedirs(out, exist_ok=True)
    spent, failed = 0.0, 0
    with open(os.path.join(out, "results.jsonl"), "w", encoding="utf-8") as results:
        for c, arm, repeat in plan(cases, first, runs):
            if spent >= total_budget:
                print("STOPPED at the total budget: $%.2f of $%.2f" % (spent, total_budget))
                return 1
            name = "%s-%s-%d" % (c["id"], arm, repeat)
            with tempfile.TemporaryDirectory(prefix="work-") as work:
                shutil.copyfile(log_path(logs, c), os.path.join(work, c["file"]))
                try:
                    p = subprocess.run(command(c, arm), cwd=work, stdin=subprocess.DEVNULL, capture_output=True,
                                       text=True, errors="replace", timeout=900)
                    stdout, stderr = p.stdout, p.stderr
                except subprocess.TimeoutExpired as e:
                    stdout = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else e.stdout or ""
                    stderr = "timed out"
                t = read_trace(stdout.splitlines())
                answer = t["text"]
                if c["answer_file"]:
                    path = os.path.join(work, c["answer_file"])
                    answer = ""
                    if os.path.isfile(path):
                        with open(path, encoding="utf-8", errors="replace") as f:
                            answer = f.read()
            with open(os.path.join(out, name + ".jsonl"), "w", encoding="utf-8") as f:
                f.write(stdout)
            with open(os.path.join(out, name + ".answer.txt"), "w", encoding="utf-8") as f:
                f.write(answer)
            score, note = grade(c, answer, logs)
            script, outside, path_taken = what_ran(t["calls"])
            row = {"case": c["id"], "plugin": c["plugin"], "real": "generated" not in c["log"], "arm": arm, "repeat": repeat,
                   "score": round(score, 3), "note": note, "script": script, "outside": outside, "tools": len(t["calls"])}
            row.update({k: t[k] for k in ("cost", "turns", "tokens", "end")})
            results.write(json.dumps(row, ensure_ascii=False) + "\n")
            results.flush()
            spent += t["cost"]
            print("::group::RUN %s score=%.2f cost=$%.3f turns=%d tokens=%d script=%s end=%s%s" % (
                name, score, t["cost"], t["turns"], t["tokens"], script, t["end"], " OUTSIDE" if outside else ""))
            print("%s\nTOOLS %s\nANSWER\n%s" % (note, path_taken, answer[:9000]))
            if c["answer_file"]:
                print("REPLY %s" % " ".join(t["text"].split())[:600])
            if t["end"] != "success":
                print("STDERR %s" % stderr.strip()[-400:])
            print("::endgroup::")
            sys.stdout.flush()
            failed = 0 if t["end"] == "success" else failed + 1
            if failed == 3:
                print("STOPPED: three runs in a row did not finish (usage limit or sign-in?)")
                return 1
    print("SPENT $%.2f" % spent)
    return 0


# ------------------------------------------------------------------ report

def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def verdict(rows):
    """SPEC-003 "큰 로그" criteria for one plugin: (word, reason)."""
    on, off = ([r for r in rows if r["arm"] == a] for a in ARMS)
    if not on or not off or not mean(r["cost"] for r in off):
        return "-", "one side has no runs"
    cases = list(dict.fromkeys(r["case"] for r in rows))
    score = lambda arm, case: mean(r["score"] for r in arm if r["case"] == case)
    gain = mean(score(on, c) for c in cases) - mean(score(off, c) for c in cases)
    better = [c for c in cases if score(on, c) - score(off, c) >= 0.05]
    saving = 1 - mean(r["cost"] for r in on) / mean(r["cost"] for r in off)
    swing = mean(spread(arm, c) for arm in (on, off) for c in cases) / mean(r["cost"] for r in rows)
    facts = "score %+.2f (better in %d of %d cases), cost %+.0f%%, repeats differ by %.0f%%" % (
        gain, len(better), len(cases), -100 * saving, 100 * swing)
    if gain >= KEEP_SCORE and len(better) >= 2:
        return "keep", facts
    if gain > -BORDER_SCORE and saving >= KEEP_SAVING and saving > swing:
        return "keep", facts
    if BORDER_SCORE <= gain < KEEP_SCORE or (gain > -BORDER_SCORE and BORDER_SAVING <= saving < KEEP_SAVING):
        return "measure again", facts
    return "retire", facts


def spread(rows, case):
    costs = [r["cost"] for r in rows if r["case"] == case]
    return max(costs) - min(costs) if len(costs) > 1 else 0.0


def report(rows):
    out = []
    for plugin in PLUGINS:
        part = [r for r in rows if r["plugin"] == plugin]
        if not part:
            continue
        out += ["### " + plugin, "", "| case | log | score on / off | cost on / off | turns on / off | tokens on / off | script used |",
                "|---|---|---|---|---|---|---|"]
        for case in list(dict.fromkeys(r["case"] for r in part)) + ["all"]:
            on, off = ([r for r in part if r["arm"] == a and case in (r["case"], "all")] for a in ARMS)
            each = lambda rs: " ".join("%.2f" % r["score"] for r in rs) if case != "all" else "%.2f" % mean(r["score"] for r in rs)
            kind = "" if case == "all" else "real" if (on or off)[0]["real"] else "made"
            out.append("| %s | %s | %s / %s | $%.3f / $%.3f | %.1f / %.1f | %d / %d | %d of %d |" % (
                case, kind, each(on), each(off), mean(r["cost"] for r in on), mean(r["cost"] for r in off),
                mean(r["turns"] for r in on), mean(r["turns"] for r in off), mean(r["tokens"] for r in on),
                mean(r["tokens"] for r in off), sum(r["script"] for r in on), len(on)))
        word, facts = verdict(part)
        out += ["", "%s: **%s**. %s" % (plugin, word, facts), ""]
    odd = [r for r in rows if r["outside"]]
    if odd:
        out += ["Runs that looked online or at the answers: " + ", ".join(
            "%s-%s-%d" % (r["case"], r["arm"], r["repeat"]) for r in odd), ""]
    out.append("Total: %d runs, $%.2f" % (len(rows), sum(r["cost"] for r in rows)))
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "check"):
        sub.add_parser(name).add_argument("logs")
    a = sub.add_parser("run")
    a.add_argument("logs")
    a.add_argument("out")
    a.add_argument("--runs", type=int, default=2, choices=range(1, 5))
    a.add_argument("--first", type=int, default=1, help="number of the first repeat, when adding repeats later")
    a.add_argument("--plugins", nargs="+", choices=PLUGINS, default=list(PLUGINS))
    a.add_argument("--only", nargs="*", default=[], help="case ids; default all")
    a.add_argument("--total-budget", type=float, default=10.0, help="start no new run once this much is spent")
    sub.add_parser("report").add_argument("out")
    args = p.parse_args(argv)
    if args.cmd == "fetch":
        fetch(args.logs)
        return 0
    if args.cmd == "check":
        return 0 if check(args.logs) else 1
    if args.cmd == "run":
        return run(args.logs, args.out, args.runs, args.first, args.plugins, args.only, args.total_budget)
    with open(os.path.join(args.out, "results.jsonl"), encoding="utf-8") as f:
        print(report([json.loads(line) for line in f if line.strip()]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
