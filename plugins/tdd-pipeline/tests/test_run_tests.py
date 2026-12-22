"""Tests for scripts/run_tests.py (red and green checks).

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_run_tests.py
Commands are small shell one-liners so no compiler is needed.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import make_run, read, run_script, tddlib, write  # noqa: E402


class RunTestsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "tests/test_a.c", "A\n")
        self.run = make_run(self.root, phase="red", task={"build_command": "true"})

    def tearDown(self):
        self.tmp.cleanup()

    def design(self, **front):
        tddlib.write_doc(os.path.join(self.run, "01-design.md"), dict({"status": "ready"}, **front))

    def tests_doc(self, **front):
        tddlib.write_doc(os.path.join(self.run, "03-tests.md"),
                         dict({"test_files": ["tests/test_a.c"]}, **front), "what the tests check")

    def call(self, *args):
        r = run_script("run_tests.py", list(args), root=self.root)
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            self.fail("no JSON on stdout: %r %r" % (r.stdout, r.stderr))
        return r.returncode, out


class RedTest(RunTestsBase):
    def test_failing_new_test_is_red(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="echo 'FAIL: test_rejects_suffix'; exit 1")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (0, "yes"))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "03-tests.md"))["red"], "yes")
        self.assertEqual(read(self.run, "03-tests.md").split("---\n", 2)[2], "what the tests check\n")

    def test_red_after_the_review_is_kept_apart(self):
        tddlib.write_doc(os.path.join(self.run, "06-code-review.md"), {"verdict": "fix"})
        self.tests_doc(new_test_command="true", red="yes")
        run_script("run_tests.py", ["red"], root=self.root)
        doc = tddlib.read_doc(os.path.join(self.run, "03-tests.md"))
        self.assertEqual((doc["red"], doc["red_after_review"]), ("yes", "no"))

    def test_passing_new_test_is_not_red(self):
        self.tests_doc(new_test_command="echo all good")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (1, "no"))

    def test_compile_error_is_not_red(self):
        self.tests_doc(new_test_command="echo 'tests/test_a.c:3:5: error: expected ; before }' >&2; exit 2")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (1, "build-error"))

    def test_missing_new_function_counts_as_red(self):
        self.design(new_functions=["parse_mtu_strict"])
        self.tests_doc(new_test_command="echo \"test_a.c:(.text+0x1f): undefined reference to \\`parse_mtu_strict'\"; exit 1")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (0, "yes"))

    def test_missing_other_function_is_build_error(self):
        self.design(new_functions=["parse_mtu_strict"])
        self.tests_doc(new_test_command="echo \"undefined reference to \\`parse_mtu_typo'\"; exit 1")
        rc, out = self.call("red")
        self.assertEqual(out["red"], "build-error")

    def test_build_failure_is_build_error(self):
        self.design(build_command="echo 'src/a.c:1:1: error: unknown type' >&2; exit 2")
        self.tests_doc(new_test_command="exit 1")
        rc, out = self.call("red")
        self.assertEqual(out["red"], "build-error")

    def test_falls_back_to_test_command(self):
        self.design(test_command="exit 1")
        self.tests_doc()
        rc, out = self.call("red")
        self.assertEqual(out["red"], "yes")

    def test_no_command_at_all(self):
        self.tests_doc()
        rc, out = self.call("red")
        self.assertEqual(rc, 2)
        self.assertIn("test command", out["error"])


class GreenTest(RunTestsBase):
    def test_pass_writes_result(self):
        self.design(test_command="echo old ok")
        self.tests_doc(new_test_command="echo new ok")
        rc, out = self.call("green")
        self.assertEqual((rc, out["status"]), (0, "pass"))
        res = tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res["round"], 1)
        self.assertEqual(res["failed"], [])

    def test_fail_lists_names_and_cuts_output(self):
        noise = "; ".join("echo line%d" % i for i in range(200))
        self.design(test_command="echo old ok")
        self.tests_doc(new_test_command=noise + "; echo 'FAIL: test_rejects_suffix'; "
                       "echo 'not ok 3 - rejects negative'; echo '[  FAILED  ] Mtu.Range'; exit 1")
        rc, out = self.call("green")
        self.assertEqual((rc, out["status"]), (1, "fail"))
        doc = read(self.run, "05-test-result.md")
        res = tddlib.parse_front_matter(doc)[0]
        self.assertEqual(res["failed"], ["test_rejects_suffix", "rejects negative", "Mtu.Range"])
        self.assertLessEqual(len(doc.split("---\n", 2)[2].splitlines()), 60)
        self.assertEqual(self.call("green")[1]["round"], 2)
        self.assertTrue(os.listdir(os.path.join(self.run, "logs")))

    def test_old_suite_failure_is_a_regression(self):
        self.design(test_command="echo 'FAIL: test_old_case'; exit 1")
        self.tests_doc(new_test_command="echo new ok")
        rc, out = self.call("green")
        res = tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))
        self.assertEqual(res["status"], "fail")
        self.assertEqual(res["regressions"], ["test_old_case"])

    def test_description_instead_of_command_is_an_error_not_a_failed_round(self):
        self.design(test_command="build lib/ then compile a small C test")
        self.tests_doc(new_test_command="echo new ok")
        rc, out = self.call("green")
        self.assertEqual(rc, 2)
        self.assertIn("not a shell command", out["error"])
        self.assertIn("01-design.md test_command", out["error"])
        self.assertFalse(os.path.exists(os.path.join(self.run, "05-test-result.md")))
        self.assertNotIn("green_rounds", tddlib.load_counters(self.run))

    def test_tampered_tests_are_restored_and_fail_the_round(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="true")
        self.assertEqual(run_script("snapshot_tests.py", ["snapshot"], root=self.root).returncode, 0)
        write(self.root, "tests/test_a.c", "weakened\n")
        rc, out = self.call("green")
        self.assertEqual(out["status"], "fail")
        self.assertEqual(read(self.root, "tests/test_a.c"), "A\n")
        res = tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))
        self.assertEqual(res["restored_tests"], ["tests/test_a.c"])

    def test_timeout(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="sleep 5")
        rc, out = self.call("green", "--timeout", "1")
        self.assertEqual(out["status"], "fail")
        self.assertIn("timed out", read(self.run, "05-test-result.md"))

    def test_report_line(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="true")
        self.call("green")
        r = run_script("run_tests.py", ["summary"], root=self.root)
        self.assertIn("status=pass", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
