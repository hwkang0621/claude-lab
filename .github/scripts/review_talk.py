#!/usr/bin/env python3
"""Review-talk experiment (SPEC-006): does a reviewer on another model, or one that can ask back, find more?

Stage 1 only. No model is called.

  material RUNS_DIR --out DIR   RUNS_DIR/<run id>/ holds the unpacked artifact of each run in RUNS. Copy what the
                                experiment may show an agent to DIR/<case>-<run id>/, score every diff.patch
                                again with the case's hidden test, and write DIR/material.json.
                                Prints one "MATERIAL ..." line per run; exit 1 if any run is not as expected.

The unpacked files were written by an agent: they are read as plain files, links are refused, and the hidden
test runs without tokens in its environment (tdd_case.hidden). Standard library only; run with `python3 -I`.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("material")
    a.add_argument("runs_dir")
    a.add_argument("--out", required=True)
    sub.add_parser("runs", help="print the run ids, one per line")
    args = p.parse_args(argv)
    if args.cmd == "runs":
        print("\n".join(RUNS))
        return 0
    try:
        return 0 if material(args.runs_dir, args.out) else 1
    except TalkError as e:
        print("error: %s" % e, file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
