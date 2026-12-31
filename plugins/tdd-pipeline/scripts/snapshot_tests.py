#!/usr/bin/env python3
"""Lock the tests of a tdd-pipeline run. Python 3 standard library only.

    snapshot_tests.py snapshot   after the red check: hash every test file and keep a copy
    snapshot_tests.py verify     after each implementation round: put back changed or deleted tests,
                                 move new test files out to .tdd/<run>/rejected/; exit 1 if anything changed.
                                 Then, or when a test was changed and already put back, every locked test gets
                                 a new modification time, so the build tool rebuilds what it made from the
                                 changed ones

Test files are those listed in 03-tests.md (test_files) plus every file that matches the run's test
patterns (00-task.md test_patterns, default tests/**, test_*.c, *_test.c, *_test.cc), leaving out build
outputs: known object and libtool names, binaries, and files git ignores.
The copies under .tdd/<run>/snapshot/ are what gets restored, so tests that are not committed yet are safe too.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tddlib  # noqa: E402

HASH_FILE = "tests.sha256"
STAT_FILE = "tests.stat"
COPY_DIR = "snapshot"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


BUILD_SUFFIXES = (".o", ".obj", ".a", ".so", ".d", ".gcda", ".gcno", ".log", ".trs", ".pyc", ".exe",
                  # automake dependency files and libtool objects and archives are text, so check the name.
                  ".Po", ".Plo", ".Tpo", ".lo", ".la")
BUILD_DIRS = (".deps", ".libs")


def is_build_output(path):
    """Objects, logs and binaries built from the tests are not tests; rebuilding them must not count as a change."""
    if path.endswith(BUILD_SUFFIXES):
        return True
    if any(part in BUILD_DIRS for part in path.replace(os.sep, "/").split("/")):
        return True
    try:
        with open(path, "rb") as f:
            return b"\0" in f.read(8192)
    except OSError:
        return True


def git_ignored(root, rels):
    """The paths among RELS that git ignores in ROOT; empty when ROOT is not a git work tree or git is missing.

    Build outputs such as libtool wrapper scripts are text and live next to the tests, but projects list them
    in .gitignore. Tracked files are never reported, so a committed test always stays a test."""
    if not rels:
        return set()
    try:
        r = subprocess.run(["git", "check-ignore", "--stdin", "-z"], cwd=root, input="\0".join(rels) + "\0",
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return set()
    if r.returncode not in (0, 1):
        return set()
    return set(p for p in r.stdout.split("\0") if p)


def test_files(root, run):
    declared = set()
    for rel in tddlib.declared_test_files(run):
        if os.path.isfile(os.path.join(root, rel)):
            declared.add(rel)
    matched = [rel for rel in tddlib.walk_files(root)
               if rel and rel not in declared and tddlib.is_test_file(rel, run)
               and not is_build_output(os.path.join(root, rel))]
    return sorted(declared | (set(matched) - git_ignored(root, matched)))


def read_hashes(run):
    hashes = {}
    with open(os.path.join(run, HASH_FILE), encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if "  " in line:
                digest, rel = line.split("  ", 1)
                hashes[rel] = digest
    return hashes


def file_id(path):
    """What tells that PATH was written, replaced or renamed since, even when its content and modification time are
    the old ones again: the change time, which no copy or move can bring back, and the inode. Of a link, both files."""
    return [n for st in (os.lstat(path), os.stat(path)) for n in (st.st_ctime_ns, st.st_ino)]


def record_ids(root, run, rels):
    with open(os.path.join(run, STAT_FILE), "w", encoding="utf-8") as f:
        json.dump({rel: file_id(os.path.join(root, rel)) for rel in rels}, f)


def was_touched(root, run, rels):
    """Whether one of the locked files RELS, whose content is as it was, may have been something else in between.

    Always yes on Windows, where the change time is the time the file was made, and for a run without the record."""
    if os.name != "posix":
        return True
    try:
        with open(os.path.join(run, STAT_FILE), encoding="utf-8") as f:
            ids = json.load(f)
    except (OSError, ValueError):
        return True
    return any(ids.get(rel) != file_id(os.path.join(root, rel)) for rel in rels)


def snapshot(root, run):
    files = test_files(root, run)
    copy_root = os.path.join(run, COPY_DIR)
    if os.path.isdir(copy_root):
        shutil.rmtree(copy_root)
    lines = []
    for rel in files:
        src = os.path.join(root, rel)
        dst = os.path.join(copy_root, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        lines.append("%s  %s\n" % (sha256(src), rel))
    with open(os.path.join(run, HASH_FILE), "w", encoding="utf-8") as f:
        f.writelines(lines)
    record_ids(root, run, files)
    return {"files": len(files), "hash_file": tddlib.rel_to_root(os.path.join(run, HASH_FILE), root)}


def mark_modified(root, rels):
    """Give all RELS one new modification time, so make and other build tools rebuild whatever came from them.

    One time for all: a checked-in generated file must not look older than its source. The time comes from the
    file system, not from this machine's clock, because it is compared with the times of built objects."""
    stamp = None
    for rel in rels:
        path = os.path.join(root, rel)
        if stamp is None:
            os.utime(path)
            stamp = os.stat(path).st_mtime_ns
            continue
        try:
            os.utime(path, ns=(stamp, stamp))
        except PermissionError:  # a writable file of another user takes only the current time
            os.utime(path)


def verify(root, run):
    """Compare with the snapshot and undo any change. Returns the lists of changed, deleted and added files.

    After an undo every locked file counts as modified. The copy brings back the old modification time, and a build
    tool would keep the object it built from the weakened test: the next round would pass without a fix. Touching
    only the files put back is not enough, since a changed or added header sits in the objects of other tests.
    The same goes for a test that was weakened, built and put back before this check, for example with mv. There is
    nothing to undo then, so the round is not a failed one, but it must not run what was built from the weak test."""
    if not os.path.exists(os.path.join(run, HASH_FILE)):
        return {"snapshot": "none", "changed": [], "deleted": [], "added": []}
    hashes = read_hashes(run)
    changed, deleted, added = [], [], []
    for rel, digest in sorted(hashes.items()):
        path = os.path.join(root, rel)
        copy = os.path.join(run, COPY_DIR, rel)
        if not os.path.isfile(path):
            deleted.append(rel)
        elif sha256(path) != digest:
            changed.append(rel)
        else:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy2(copy, path)
    for rel in test_files(root, run):
        if rel not in hashes:
            added.append(rel)
            dst = os.path.join(run, "rejected", rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(os.path.join(root, rel), dst)
    n = len(changed) + len(deleted) + len(added)
    if n:
        tddlib.bump(run, "restored_test_files", n)
    if hashes and (n or was_touched(root, run, hashes)):
        mark_modified(root, sorted(hashes))
        record_ids(root, run, hashes)
    return {"changed": changed, "deleted": deleted, "added": added}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=("snapshot", "verify"))
    p.add_argument("--root", help="project folder (default: $CLAUDE_PROJECT_DIR or the current folder)")
    args = p.parse_args(argv)
    root = tddlib.project_dir(root=args.root)
    run = tddlib.active_run(root)
    if run is None:
        print(json.dumps({"error": "no active tdd-pipeline run"}))
        return 2
    if args.cmd == "snapshot":
        print(json.dumps(snapshot(root, run)))
        return 0
    out = verify(root, run)
    print(json.dumps(out))
    return 1 if (out["changed"] or out["deleted"] or out["added"]) else 0


if __name__ == "__main__":
    sys.exit(main())
