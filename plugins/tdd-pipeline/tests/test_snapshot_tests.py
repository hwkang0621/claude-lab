"""Tests for scripts/snapshot_tests.py (hash the locked tests, restore them if they change).

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_snapshot_tests.py
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import make_run, read, run_script, tddlib, write  # noqa: E402


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "tests/test_a.c", "A\n")
        write(self.root, "check/mtu_check.c", "M\n")
        write(self.root, "src/a.c", "S\n")
        self.run = make_run(self.root, phase="red")
        tddlib.write_doc(os.path.join(self.run, "03-tests.md"), {"test_files": ["check/mtu_check.c"]})
        r = run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["files"], 2)

    def tearDown(self):
        self.tmp.cleanup()

    def verify(self):
        r = run_script("snapshot_tests.py", ["verify"], root=self.root)
        return r.returncode, json.loads(r.stdout)

    def test_hash_file_lists_tests_only(self):
        lines = read(self.run, "tests.sha256").splitlines()
        self.assertEqual(sorted(l.split("  ", 1)[1] for l in lines), ["check/mtu_check.c", "tests/test_a.c"])

    def test_unchanged_passes(self):
        write(self.root, "src/a.c", "changed source is fine\n")
        rc, out = self.verify()
        self.assertEqual(rc, 0)
        self.assertEqual(out, {"changed": [], "deleted": [], "added": []})

    def test_changed_and_deleted_tests_are_restored(self):
        write(self.root, "tests/test_a.c", "weakened\n")
        os.remove(os.path.join(self.root, "check", "mtu_check.c"))
        rc, out = self.verify()
        self.assertEqual(rc, 1)
        self.assertEqual(out["changed"], ["tests/test_a.c"])
        self.assertEqual(out["deleted"], ["check/mtu_check.c"])
        self.assertEqual(read(self.root, "tests/test_a.c"), "A\n")
        self.assertEqual(read(self.root, "check/mtu_check.c"), "M\n")
        self.assertEqual(tddlib.load_counters(self.run).get("restored_test_files"), 2)
        self.assertEqual(self.verify()[0], 0)

    def test_new_test_file_is_moved_out(self):
        write(self.root, "tests/test_extra.c", "new\n")
        rc, out = self.verify()
        self.assertEqual(rc, 1)
        self.assertEqual(out["added"], ["tests/test_extra.c"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "tests", "test_extra.c")))
        self.assertTrue(os.path.exists(os.path.join(self.run, "rejected", "tests", "test_extra.c")))

    def test_build_outputs_are_not_tests(self):
        with open(os.path.join(self.root, "tests", "test_a"), "wb") as f:
            f.write(b"\x7fELF\0\0binary")
        write(self.root, "tests/test_a.o", "obj")
        write(self.root, "tests/test-suite.log", "log")
        rc, out = self.verify()
        self.assertEqual(rc, 0, out)

    def test_verify_without_snapshot_is_a_no_op(self):
        os.remove(os.path.join(self.run, "tests.sha256"))
        rc, out = self.verify()
        self.assertEqual(rc, 0)
        self.assertEqual(out.get("snapshot"), "none")

    def test_no_active_run(self):
        tddlib.write_phase(self.run, "done")
        r = run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
