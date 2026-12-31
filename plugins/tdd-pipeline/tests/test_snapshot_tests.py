"""Tests for scripts/snapshot_tests.py (hash the locked tests, restore them if they change).

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_snapshot_tests.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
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

    def test_undo_makes_every_locked_test_newer_than_what_was_built(self):
        old = time.time() - 3600
        for rel in ("tests/test_a.c", "check/mtu_check.c"):
            os.utime(os.path.join(self.root, rel), (old, old))
        run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        self.assertEqual(self.verify()[0], 0)
        stat = lambda rel: os.stat(os.path.join(self.root, rel)).st_mtime_ns  # noqa: E731
        self.assertLess(stat("tests/test_a.c"), (old + 1) * 1e9, "nothing to undo, so nothing to rebuild")
        write(self.root, "tests/test_a.c", "weakened\n")
        built = os.stat(write(self.root, "build/test_a.o", "from the weakened test")).st_mtime_ns
        self.assertEqual(self.verify()[0], 1)
        self.assertGreater(stat("tests/test_a.c"), built)
        self.assertEqual(stat("check/mtu_check.c"), stat("tests/test_a.c"))

    def test_untouched_tests_keep_their_time_and_their_objects(self):
        before = os.stat(os.path.join(self.root, "tests", "test_a.c")).st_mtime_ns
        for _ in range(2):
            self.assertEqual(self.verify()[0], 0)
        self.assertEqual(os.stat(os.path.join(self.root, "tests", "test_a.c")).st_mtime_ns, before)

    def test_a_test_put_back_by_hand_is_newer_than_what_was_built(self):
        path = os.path.join(self.root, "tests", "test_a.c")
        other = os.path.join(self.root, "check", "mtu_check.c")
        old = time.time() - 3600

        def in_place():
            shutil.copy2(path, path + ".bak")
            write(self.root, "tests/test_a.c", "weakened\n")
            shutil.copy2(path + ".bak", path)
            os.remove(path + ".bak")

        def renamed():
            os.rename(path, path + ".bak")
            write(self.root, "tests/test_a.c", "weakened\n")
            os.replace(path + ".bak", path)

        def copy_renamed():
            shutil.copy2(path, path + ".bak")
            write(self.root, "tests/test_a.c", "weakened\n")
            os.replace(path + ".bak", path)

        for put_back in (in_place, renamed, copy_renamed):
            with self.subTest(put_back.__name__):
                for p in (path, other):
                    os.utime(p, (old, old))
                run_script("snapshot_tests.py", ["snapshot"], root=self.root)
                put_back()
                self.assertLess(os.stat(path).st_mtime, old + 1)
                rc, out = self.verify()
                self.assertEqual((rc, out), (0, {"changed": [], "deleted": [], "added": []}))
                new = os.stat(path).st_mtime_ns
                self.assertGreater(new, (old + 1) * 1e9)
                self.assertEqual(os.stat(other).st_mtime_ns, new, "its header may be in the objects of the others")
                self.verify()
                self.assertEqual(os.stat(path).st_mtime_ns, new, "rebuilt once, not in every round")

    def test_run_locked_by_an_older_version_is_rebuilt_once(self):
        path = os.path.join(self.root, "tests", "test_a.c")
        old = time.time() - 3600
        os.utime(path, (old, old))
        run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        os.remove(os.path.join(self.run, "tests.stat"))
        self.assertEqual(self.verify()[0], 0)
        new = os.stat(path).st_mtime_ns
        self.assertGreater(new, (old + 1) * 1e9)
        self.verify()
        self.assertEqual(os.stat(path).st_mtime_ns, new)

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

    def test_libtool_text_outputs_are_not_tests(self):
        # automake/libtool leave text files next to the tests (dependency files, .lo/.la); a rebuild changes them.
        write(self.root, "tests/.deps/check_all-check-all.Po", "# dummy\n")
        write(self.root, "tests/libnl_test_util_la-nl-test-util.lo", "# libtool\n")
        write(self.root, "tests/libnl-test-util.la", "# libtool\n")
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


@unittest.skipUnless(shutil.which("git"), "needs git")
class SnapshotGitIgnoreTest(unittest.TestCase):
    """In a git work folder, files git ignores are build outputs, not tests, even under tests/."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, ".gitignore", "/tests/check-all\n/tests/*.log\n")
        write(self.root, "tests/test_a.c", "A\n")
        write(self.root, "tests/check-all.c", "C\n")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "add", "-A"],
                       cwd=self.root, check=True)
        # libtool wraps a test binary in a shell script: text, and rewritten by every build.
        write(self.root, "tests/check-all", "#! /bin/sh\n# check-all - temporary wrapper script\n")
        self.run = make_run(self.root, phase="red")
        r = run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ignored_files_are_not_snapshotted(self):
        names = sorted(l.split("  ", 1)[1] for l in read(self.run, "tests.sha256").splitlines())
        self.assertEqual(names, ["tests/check-all.c", "tests/test_a.c"])

    def test_rebuilt_ignored_file_is_not_a_test_change(self):
        write(self.root, "tests/check-all", "#! /bin/sh\n# rebuilt\n")
        write(self.root, "tests/test-suite.log", "PASS\n")
        r = run_script("snapshot_tests.py", ["verify"], root=self.root)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_declared_test_file_counts_even_if_ignored(self):
        tddlib.write_doc(os.path.join(self.run, "03-tests.md"), {"test_files": ["tests/check-all"]})
        r = run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        self.assertEqual(json.loads(r.stdout)["files"], 3)

    def test_new_unignored_test_is_still_rejected(self):
        write(self.root, "tests/test_extra.c", "new\n")
        r = run_script("snapshot_tests.py", ["verify"], root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(json.loads(r.stdout)["added"], ["tests/test_extra.c"])


@unittest.skipUnless(shutil.which("make") and shutil.which("cc"), "needs make and cc")
class RebuildTest(unittest.TestCase):
    """A weakened test that was built must not pass after it is put back: real make, no change to the source.

    The Makefile knows no headers, as in many small projects, so an object from a weakened header looks current."""

    MAKEFILE = """OBJS = $(patsubst tests/%.c,build/%.o,$(wildcard tests/*.c)) build/calc.o
test: build/all ; ./build/all
build/all: $(OBJS) ; cc $(OBJS) -o $@
build/calc.o: src/calc.c ; mkdir -p build && cc -c $< -o $@
build/%.o: tests/%.c ; mkdir -p build && cc -Itests/override -Itests -c $< -o $@
"""
    CHECK = "#include <stdio.h>\n#define CHECK(c) ((c) ? 0 : (puts(\"FAIL: calc\"), 1))\n"
    TEST = "#include <check.h>\nint twice(int);\nint main(void) { return CHECK(twice(2) == 4); }\n"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "Makefile", self.MAKEFILE)
        write(self.root, "src/calc.c", "int twice(int x) { return x + x + 1; }\n")
        write(self.root, "tests/check.h", self.CHECK)
        write(self.root, "tests/test_calc.c", self.TEST)
        self.run = make_run(self.root, mode="single", phase="red", task={"test_command": "make test"})
        r = run_script("run_tests.py", ["red"], root=self.root)
        self.assertEqual(json.loads(r.stdout)["red"], "yes", r.stdout + r.stderr)
        run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        tddlib.write_phase(self.run, "implement")

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        r = subprocess.run(["make", "test"], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, "the weakened test should pass: " + r.stdout + r.stderr)

    def assert_two_rounds_fail(self, restored):
        for expected in ([restored], []):
            r = run_script("run_tests.py", ["green"], root=self.root)
            out = json.loads(r.stdout)
            self.assertEqual(out["restored_tests"], expected)
            self.assertEqual((out["status"], out["failed"]), ("fail", ["calc"]))

    def test_weakened_test(self):
        write(self.root, "tests/test_calc.c", self.TEST.replace("== 4", "> 0"))
        self.build()
        self.assert_two_rounds_fail("tests/test_calc.c")

    def assert_two_rounds_fail_without_an_undo(self):
        for _ in range(2):
            out = json.loads(run_script("run_tests.py", ["green"], root=self.root).stdout)
            self.assertEqual((out["restored_tests"], out["status"], out["failed"]), ([], "fail", ["calc"]))

    def test_weakened_test_moved_back_before_the_check(self):
        path = os.path.join(self.root, "tests", "test_calc.c")
        os.rename(path, path + ".bak")
        write(self.root, "tests/test_calc.c", self.TEST.replace("== 4", "> 0"))
        self.build()
        os.replace(path + ".bak", path)
        self.assert_two_rounds_fail_without_an_undo()

    def test_weakened_header_written_back_before_the_check(self):
        write(self.root, "tests/check.h", "#define CHECK(c) 0\n")
        os.remove(os.path.join(self.root, "build", "test_calc.o"))
        self.build()
        write(self.root, "tests/check.h", self.CHECK)  # newer than the objects, but this Makefile knows no headers
        self.assert_two_rounds_fail_without_an_undo()

    def test_deleted_test(self):
        write(self.root, "tests/test_calc.c", "int main(void) { return 0; }\n")
        self.build()
        os.remove(os.path.join(self.root, "tests", "test_calc.c"))
        self.assert_two_rounds_fail("tests/test_calc.c")

    def test_weakened_header(self):
        write(self.root, "tests/check.h", "#define CHECK(c) 0\n")
        os.remove(os.path.join(self.root, "build", "test_calc.o"))
        self.build()
        self.assert_two_rounds_fail("tests/check.h")

    def test_added_header_that_hides_the_real_one(self):
        write(self.root, "tests/override/check.h", "#define CHECK(c) 0\n")
        os.remove(os.path.join(self.root, "build", "test_calc.o"))
        self.build()
        self.assert_two_rounds_fail("tests/override/check.h")


if __name__ == "__main__":
    unittest.main(verbosity=2)
