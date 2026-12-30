#!/usr/bin/env python3
"""Ask the user before the tests are written when a run changed the spec. Python 3 standard library only.

    spec_confirm.py show    what the user has not confirmed yet, as JSON:
                            {"confirm": "off" | "not needed"} or
                            {"confirm": "needed", "code": "4f1c2a9b", "changes": "added   NET-004: ..."}

Off unless .tdd/confirm-spec says `on` or the run started with --confirm-spec on. Then .tdd/<run>/spec-agreed/ holds
the spec as the user last agreed to it, at first the spec the run started with. While the spec folder says something
else, state.py refuses every step after the design and guard_tests.py refuses test files. Only spec_answer.py, the
hook that sees the user's answer to the question, brings spec-agreed/ up to date.

Spaces, empty lines and the order of criteria are no change. Lines that are not criteria count too, since a
criterion can go on in a second line.
"""
import argparse
import difflib
import hashlib
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spec_trace  # noqa: E402
import tddlib  # noqa: E402

AGREED = "spec-agreed"
COUNTER = "spec_confirmed"
LEFT_OPEN = "spec_left_open"


def enabled(run):
    return tddlib.read_doc(os.path.join(run, "00-task.md")).get("confirm_spec") is True


def spec_dir(run):
    return str(tddlib.read_doc(os.path.join(run, "00-task.md")).get("spec_dir") or "specs")


def read_spec(folder):
    """({id: (removed, text)}, {file: other lines}). A second line with the same ID is an other line."""
    criteria, other = {}, {}
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, folder).replace(os.sep, "/")
            with open(path, "rb") as f:
                data = f.read()
            if b"\0" in data:
                other[rel] = ["(binary, sha256 %s)" % hashlib.sha256(data).hexdigest()[:12]]
                continue
            for line in data.decode("utf-8", "replace").splitlines():
                line = " ".join(line.split())
                m = spec_trace.CRITERION.match(line)
                if m and m.group(1) not in criteria:
                    criteria[m.group(1)] = (bool(m.group(2)), m.group(3))
                elif line:
                    other.setdefault(rel, []).append(line)
    return criteria, other


def changes(root, run):
    """What the spec folder says that the user has not agreed to, as text; empty when there is nothing."""
    old, old_other = read_spec(os.path.join(run, AGREED))
    new, new_other = read_spec(os.path.join(root, spec_dir(run)))
    out = []
    for cid in sorted(set(old) | set(new), key=spec_trace.id_key):
        was_gone, was = old.get(cid, (True, None))
        gone, text = new.get(cid, (True, None))
        if gone and was_gone:
            continue  # a number that was never active, or a note on one that is gone
        if gone:
            out.append("removed %s: %s%s" % (cid, was, "" if cid in new else " (its line was deleted)"))
        elif was_gone:
            out.append("added   %s: %s%s" % (cid, text, " (this number was removed before)" if cid in old else ""))
        elif text != was:
            out += ["changed %s: %s" % (cid, text), "    was: %s" % was]
    for rel in sorted(set(old_other) | set(new_other)):
        diff = [l for l in difflib.ndiff(old_other.get(rel, []), new_other.get(rel, [])) if l[:2] in ("+ ", "- ")]
        if diff:
            out += ["other lines in %s:" % rel] + ["    " + l for l in diff]
    return "\n".join(out)


def code(text):
    """Ties an answer to the text it was given for."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def waiting(root, run):
    return enabled(run) and bool(changes(root, run))


def state(root, run):
    """'waiting', 'confirmed' or 'unchanged'; None when the option is off."""
    if not enabled(run):
        return None
    if changes(root, run):
        return "waiting"
    return "confirmed" if tddlib.load_counters(run).get(COUNTER) else "unchanged"


def copy_spec(src, run):
    dst = os.path.join(run, AGREED)
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    if os.path.isdir(src):
        shutil.copytree(src, dst)
    else:
        os.makedirs(dst)


def agree(root, run):
    copy_spec(os.path.join(root, spec_dir(run)), run)
    tddlib.bump(run, COUNTER)


def left_open(run):
    """Whether RUN ended, or was abandoned, while it waited. What the user writes after a settled run is theirs."""
    return (tddlib.read_phase(run) not in tddlib.INACTIVE_PHASES
            or bool(tddlib.load_counters(run).get(LEFT_OPEN)))


def begin(root, run, previous):
    """Set the agreed spec of a new run. Returns the id of the previous run when that one still waited: its text is
    in the spec folder now, and nobody agreed to it."""
    if previous and left_open(previous) and spec_dir(previous) == spec_dir(run) and waiting(root, previous):
        copy_spec(os.path.join(previous, AGREED), run)
        return os.path.basename(previous)
    copy_spec(os.path.join(root, spec_dir(run)), run)
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=("show",))
    p.add_argument("--root", help="project folder (default: $CLAUDE_PROJECT_DIR or the current folder)")
    args = p.parse_args(argv)
    root = tddlib.project_dir(root=args.root)
    run = tddlib.active_run(root)
    if run is None:
        print(json.dumps({"error": "no active tdd-pipeline run"}))
        return 2
    if not enabled(run):
        out = {"confirm": "off"}
    else:
        text = changes(root, run)
        out = {"confirm": "needed", "code": code(text), "changes": text} if text else {"confirm": "not needed"}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
