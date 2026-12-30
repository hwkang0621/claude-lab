#!/usr/bin/env python3
"""Trace spec criteria to tests for a tdd-pipeline run. Python 3 standard library only.

    spec_trace.py [--root DIR] [--strict]

Compares the spec folder (00-task.md spec_dir, default specs/) with the copy taken when the run started
(.tdd/<run>/spec-base/) and reads criterion lines of the form

    - NET-003: text            (also - **NET-003**: text)
    - NET-002 (removed): text  (a removed criterion stays in the file; its ID is never used again)

Tests point at criteria with a comment such as  /* spec: NET-003 */  or  // spec: NET-003, NET-004 .
Tests are the files snapshot_tests.py locks, so build outputs and other files git ignores are not read.
Writes .tdd/<run>/spec-trace.md and prints JSON with:

    added, changed, removed        IDs by what this run did to the spec
    deleted_without_mark           removed IDs whose line was deleted instead of marked (removed)
    reused                         IDs that were removed before and are active again (not allowed)
    retest                         "file:line ID" of tests that point at a changed or removed ID
    uncovered                      active IDs that no test points at

--strict exits 1 when an ID is reused or a criterion was deleted without the (removed) mark.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snapshot_tests  # noqa: E402
import tddlib  # noqa: E402

ID = r"[A-Z][A-Z0-9]*-\d+"
CRITERION = re.compile(r"^\s*[-*]\s+\**(%s)\**\s*(\((?:removed|삭제)\)|\[(?:removed|삭제)\])?\s*:?\**\s*(.*?)\s*$" % ID)
TEST_REF = re.compile(r"\bspec:\s*(%s(?:\s*,\s*%s)*)" % (ID, ID))


def read_criteria(folder):
    """{id: (removed, text)} for every .md file under folder."""
    out = {}
    if not os.path.isdir(folder):
        return out
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames.sort()
        for name in sorted(filenames):
            if not name.endswith(".md"):
                continue
            with open(os.path.join(dirpath, name), encoding="utf-8", errors="replace") as f:
                for line in f:
                    m = CRITERION.match(line)
                    if m:
                        out[m.group(1)] = (bool(m.group(2)), " ".join(m.group(3).split()))
    return out


def test_refs(root, run):
    refs = []
    # The files snapshot_tests.py locks: a test pattern also matches what a build leaves under build/test/.
    for rel in snapshot_tests.test_files(root, run):
        try:
            with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
                for n, line in enumerate(f, 1):
                    for m in TEST_REF.finditer(line):
                        for cid in re.findall(ID, m.group(1)):
                            refs.append((rel, n, cid))
        except OSError:
            continue
    return refs


def id_key(cid):
    area, num = cid.rsplit("-", 1)
    return (area, int(num))


def trace(root, run):
    spec_dir = str(tddlib.read_doc(os.path.join(run, "00-task.md")).get("spec_dir") or "specs")
    base = read_criteria(os.path.join(run, "spec-base"))
    cur = read_criteria(os.path.join(root, spec_dir))
    added, changed, removed, deleted, reused = [], [], [], [], []
    for cid, (gone, text) in cur.items():
        if cid not in base:
            if not gone:
                added.append(cid)
        elif base[cid][0] and not gone:
            reused.append(cid)
        elif gone and not base[cid][0]:
            removed.append(cid)
        elif not gone and text != base[cid][1]:
            changed.append(cid)
    for cid, (gone, _text) in base.items():
        if cid not in cur and not gone:
            removed.append(cid)
            deleted.append(cid)
    refs = test_refs(root, run)
    touched = set(changed) | set(removed)
    retest = ["%s:%d %s" % (rel, n, cid) for rel, n, cid in refs if cid in touched]
    covered = {cid for _rel, _n, cid in refs}
    active = [cid for cid, (gone, _t) in cur.items() if not gone]
    uncovered = [cid for cid in active if cid not in covered]
    srt = lambda xs: sorted(set(xs), key=id_key)  # noqa: E731
    return {"spec_dir": spec_dir, "added": srt(added), "changed": srt(changed), "removed": srt(removed),
            "deleted_without_mark": srt(deleted), "reused": srt(reused), "retest": sorted(set(retest)),
            "uncovered": srt(uncovered)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", help="project folder (default: $CLAUDE_PROJECT_DIR or the current folder)")
    p.add_argument("--strict", action="store_true", help="exit 1 on a reused ID or an unmarked deletion")
    args = p.parse_args(argv)
    root = tddlib.project_dir(root=args.root)
    run = tddlib.current_run(root)
    if run is None:
        print(json.dumps({"error": "no tdd-pipeline run"}))
        return 2
    out = trace(root, run)
    body = ("Tests listed under retest point at a criterion this run changed or removed: rewrite or delete them. "
            "Criteria under uncovered have no test yet.")
    tddlib.write_doc(os.path.join(run, "spec-trace.md"), out, body)
    print(json.dumps(out, ensure_ascii=False))
    if args.strict and (out["reused"] or out["deleted_without_mark"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
