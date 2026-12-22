"""Tests for scripts/tddlib.py (front matter, paths, run state).

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_tddlib.py
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import tddlib  # noqa: E402


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()

DESIGN = """---
stage: design
status: ready   # ready or blocked
spec_files: [specs/attr-parsing.md]
criteria:
  - id: ATTR-004
    change: added
    test_hint: "a zero-length attribute: parse it"
  - id: ATTR-001
    change: kept
files: [lib/attr.c, "lib/attr #2.c"]
new_functions: []
build_command: make -j4
test_map:
  ATTR-004: [test_zero_len]
  "ATTR-001": test_basic
round: 2
---
Cause: the length check skips zero.
"""


class FrontMatterTest(unittest.TestCase):
    def test_parse_design(self):
        fm, body = tddlib.parse_front_matter(DESIGN)
        self.assertEqual(fm["stage"], "design")
        self.assertEqual(fm["status"], "ready")
        self.assertEqual(fm["spec_files"], ["specs/attr-parsing.md"])
        self.assertEqual(fm["criteria"][0], {"id": "ATTR-004", "change": "added",
                                             "test_hint": "a zero-length attribute: parse it"})
        self.assertEqual(fm["criteria"][1], {"id": "ATTR-001", "change": "kept"})
        self.assertEqual(fm["files"], ["lib/attr.c", "lib/attr #2.c"])
        self.assertEqual(fm["new_functions"], [])
        self.assertEqual(fm["build_command"], "make -j4")
        self.assertEqual(fm["test_map"], {"ATTR-004": ["test_zero_len"], "ATTR-001": "test_basic"})
        self.assertEqual(fm["round"], 2)
        self.assertTrue(body.startswith("Cause:"))

    def test_block_list_of_scalars_and_no_front_matter(self):
        fm, _ = tddlib.parse_front_matter("---\ntest_files:\n  - tests/a.c\n  - tests/b.c\n---\n")
        self.assertEqual(fm["test_files"], ["tests/a.c", "tests/b.c"])
        self.assertEqual(tddlib.parse_front_matter("no front matter")[0], {})

    def test_set_key_replaces_block_value_and_keeps_body(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "03-tests.md")
            with open(p, "w") as f:
                f.write("---\ntest_files:\n  - tests/a.c\nred: no\nnew_test_command: make t\n---\nbody line\n")
            tddlib.set_front_matter_key(p, "red", "yes")
            tddlib.set_front_matter_key(p, "test_files", ["tests/b.c"])
            tddlib.set_front_matter_key(p, "note", "a: b")
            fm, body = tddlib.parse_front_matter(_read(p))
            self.assertEqual(fm["red"], "yes")
            self.assertEqual(fm["test_files"], ["tests/b.c"])
            self.assertEqual(fm["new_test_command"], "make t")
            self.assertEqual(fm["note"], "a: b")
            self.assertEqual(body, "body line\n")

    def test_set_key_on_file_without_front_matter(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.md")
            with open(p, "w") as f:
                f.write("text\n")
            tddlib.set_front_matter_key(p, "red", "no")
            fm, body = tddlib.parse_front_matter(_read(p))
            self.assertEqual(fm, {"red": "no"})
            self.assertEqual(body, "text\n")

    def test_write_doc_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "05.md")
            front = {"status": "fail", "failed": ["t1", "t 2"], "round": 3, "note": "x: y", "empty": ""}
            tddlib.write_doc(p, front, "out")
            self.assertEqual(tddlib.read_doc(p), front)


class PathTest(unittest.TestCase):
    def test_rel_to_root(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(tddlib.rel_to_root(os.path.join(root, "a", "b.c"), root), "a/b.c")
            self.assertEqual(tddlib.rel_to_root("a/../c.c", root), "c.c")
            self.assertIsNone(tddlib.rel_to_root(os.path.join(root, "..", "x.c"), root))
            self.assertIsNone(tddlib.rel_to_root("", root))

    def test_patterns(self):
        pats = tddlib.DEFAULT_TEST_PATTERNS
        for rel in ("tests/test_a.c", "tests/sub/x.h", "lib/tests/y.c", "src/test_a.c", "src/a_test.cc", "a_test.c"):
            self.assertTrue(tddlib.matches_test_pattern(rel, pats), rel)
        for rel in ("src/main.c", "src/contest.c", "testsuite.c", "src/tests.c"):
            self.assertFalse(tddlib.matches_test_pattern(rel, pats), rel)
        self.assertTrue(tddlib.matches_test_pattern("t/check_x.c", ["t/*.c"]))

    def test_role_of(self):
        self.assertEqual(tddlib.role_of(None), "main")
        self.assertEqual(tddlib.role_of("tdd-pipeline:implementer"), "implementer")
        self.assertEqual(tddlib.role_of("other:implementer"), "other:implementer")
        self.assertEqual(tddlib.role_of("Explore"), "Explore")


class RunStateTest(unittest.TestCase):
    def test_active_run_follows_phase(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(tddlib.active_run(root))
            run = os.path.join(root, ".tdd", "r1")
            os.makedirs(run)
            with open(os.path.join(root, ".tdd", "current"), "w") as f:
                f.write("r1\n")
            self.assertIsNone(tddlib.active_run(root))  # no phase yet
            tddlib.write_phase(run, "implement")
            self.assertEqual(tddlib.active_run(root), run)
            tddlib.write_phase(run, "done")
            self.assertIsNone(tddlib.active_run(root))
            self.assertEqual(tddlib.current_run(root), run)

    def test_bad_current_is_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".tdd"))
            with open(os.path.join(root, ".tdd", "current"), "w") as f:
                f.write("../../etc\n")
            self.assertIsNone(tddlib.current_run(root))

    def test_mode_and_counters(self):
        with tempfile.TemporaryDirectory() as run:
            self.assertEqual(tddlib.run_mode(run), "single")
            tddlib.write_doc(os.path.join(run, "00-task.md"), {"mode": "lean"})
            self.assertEqual(tddlib.run_mode(run), "lean")
            self.assertEqual(tddlib.bump(run, "green_rounds"), 1)
            self.assertEqual(tddlib.bump(run, "green_rounds"), 2)
            self.assertEqual(tddlib.load_counters(run), {"green_rounds": 2})
            self.assertTrue(tddlib.guard_enabled("single"))
            self.assertFalse(tddlib.guard_enabled("subagent"))
            self.assertFalse(tddlib.green_hook_enabled("single"))
            self.assertTrue(tddlib.green_hook_enabled("lean"))


class CommandProblemTest(unittest.TestCase):
    def test_runnable_commands_pass(self):
        for cmd in ("make test", "make -C tests test", "./configure && make -j4 SUBDIRS=lib",
                    "CC=gcc make check", "cd tests && make", "tests/json_writer/run.sh", "", "  "):
            self.assertIsNone(tddlib.command_problem(cmd), cmd)

    def test_description_is_a_problem(self):
        p = tddlib.command_problem("build lib/ then compile a small C test linked against lib/libutil.a")
        self.assertIn("build", p)

    def test_unknown_program_after_assignments(self):
        self.assertIn("no-such-tool-xyz", tddlib.command_problem("CC=gcc no-such-tool-xyz --run"))

    def test_unbalanced_quotes(self):
        self.assertIsNotNone(tddlib.command_problem("make 'test"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
