"""Tests for scripts/state.py (start a run, move between steps, write the diff, report).

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_state.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import read, run_script, tddlib, write  # noqa: E402

HAVE_GIT = shutil.which("git") is not None


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(args),
                   cwd=root, check=True, capture_output=True)


class StateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "specs/mtu.md", "- MTU-001: x\n")
        write(self.root, "src/mtu.c", "int x;\n")

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, *args, stdin=None):
        r = run_script("state.py", ["start"] + list(args), root=self.root, stdin=stdin)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_start_creates_run(self):
        out = self.start("--goal", "parse_mtu accepts 1500abc", "--test", "make test")
        run = out["run_dir"]
        # ADR 0012: one context with the test lock is the default.
        self.assertEqual(out["mode"], "single")
        self.assertEqual(tddlib.current_run(self.root), os.path.join(self.root, run))
        task = tddlib.read_doc(os.path.join(self.root, run, "00-task.md"))
        self.assertEqual(task["mode"], "single")
        self.assertEqual(task["test_command"], "make test")
        self.assertEqual(task["spec_dir"], "specs")
        self.assertIn("parse_mtu accepts 1500abc", read(self.root, run + "/00-task.md"))
        self.assertEqual(read(self.root, run + "/spec-base/mtu.md"), "- MTU-001: x\n")
        self.assertEqual(tddlib.read_phase(os.path.join(self.root, run)), "design")

    def test_goal_from_stdin_and_mode_file(self):
        write(self.root, ".tdd/mode", "lean\n")
        out = self.start("--goal", "-", stdin="line one\nline two: with colon\n")
        self.assertEqual(out["mode"], "lean")
        body = read(self.root, out["run_dir"] + "/00-task.md")
        self.assertIn("line two: with colon", body)
        self.assertEqual(self.start("--goal", "x", "--mode", "single")["mode"], "single")

    def test_test_patterns_file(self):
        write(self.root, ".tdd/test-patterns", "\ufeff# tests of this project\n\n  test/**  \r\nspec_[ab].cc\n")
        out = self.start("--goal", "g")
        run = os.path.join(self.root, out["run_dir"])
        self.assertEqual(out["test_patterns"], ["test/**", "spec_[ab].cc"])
        self.assertEqual(tddlib.test_patterns(run), ("test/**", "spec_[ab].cc"))
        for rel, expected in (("test/net/timer.cc", True), ("lib/spec_a.cc", True), ("src/timer.cc", False),
                              ("tests/timer.cc", False)):  # the file replaces the defaults
            self.assertEqual(tddlib.is_test_file(rel, run), expected, rel)

    def test_no_test_patterns_means_the_defaults(self):
        for text in (None, "", "# nothing yet\n\n"):
            if text is not None:
                write(self.root, ".tdd/test-patterns", text)
            out = self.start("--goal", "g")
            self.assertNotIn("test_patterns", out)
            run = os.path.join(self.root, out["run_dir"])
            self.assertEqual(tddlib.test_patterns(run), tddlib.DEFAULT_TEST_PATTERNS)

    def test_test_pattern_that_never_matches_is_refused(self):
        write(self.root, "test/a.cc", "A\n")
        for pattern, hint in (("test", "write test/**"), ("test/", "write test/**"), ("newtests/", "write newtests/**"),
                              ("./test/**", "relative"), ("/test/**", "relative"), ("**/test/**", "at any depth")):
            write(self.root, ".tdd/test-patterns", pattern + "\n")
            r = run_script("state.py", ["start", "--goal", "g"], root=self.root)
            self.assertEqual(r.returncode, 2, pattern)
            self.assertIn(hint, json.loads(r.stdout)["error"])

    def test_test_patterns_file_decides_what_is_locked(self):
        write(self.root, "test/net/timer.cc", "R\n")
        write(self.root, ".tdd/test-patterns", "test/**\n")
        out = self.start("--goal", "g")
        r = run_script("snapshot_tests.py", ["snapshot"], root=self.root)
        self.assertEqual(json.loads(r.stdout)["files"], 1)
        run_script("state.py", ["phase", "implement"], root=self.root)
        r = run_script("guard_tests.py", root=self.root,
                       stdin={"tool_name": "Edit", "tool_input": {"file_path": os.path.join(self.root, "test/net/timer.cc")}})
        self.assertEqual(r.returncode, 2, out)

    def test_setting_that_is_not_utf8_is_refused(self):
        for name, args in (("test-patterns", []), ("mode", []), ("confirm-spec", []),
                           ("second-reviewer", ["--mode", "reviewed"])):
            for data in ("# \uc2dc\ud5d8\ntest/**\n".encode("cp949"), "on\n".encode("utf-16")):
                with self.subTest(name=name, data=data):
                    path = write(self.root, ".tdd/" + name, "")
                    with open(path, "wb") as f:
                        f.write(data)
                    r = run_script("state.py", ["start", "--goal", "g"] + args, root=self.root)
                    self.assertEqual((r.returncode, r.stderr), (2, ""))
                    self.assertIn(".tdd/%s is not UTF-8" % name, json.loads(r.stdout)["error"])
                    self.assertIsNone(tddlib.current_run(self.root))
                    os.remove(path)

    def test_settings_with_a_byte_order_mark(self):
        write(self.root, ".tdd/mode", "\ufefflean\n")
        write(self.root, ".tdd/confirm-spec", "\ufeffon\n")
        out = self.start("--goal", "g")
        self.assertEqual((out["mode"], out["confirm_spec"]), ("lean", True))

    def test_spec_dir_that_holds_the_run_state_is_refused(self):
        for i, spec_dir in enumerate((".", "./", "", "..", "specs/..", "{project}", ".tdd", "../link")):
            with self.subTest(spec_dir=spec_dir):
                project = os.path.join(self.root, str(i), "project")
                write(project, "specs/mtu.md", "- MTU-001: x\n")
                if spec_dir == "../link":
                    os.symlink("project", os.path.join(self.root, str(i), "link"))
                r = run_script("state.py", ["start", "--goal", "g", "--spec-dir", spec_dir.format(project=project)],
                               root=project)
                self.assertEqual((r.returncode, r.stderr[-200:]), (2, ""))
                self.assertIn("--spec-dir", json.loads(r.stdout)["error"])
                self.assertFalse(os.path.exists(os.path.join(project, ".tdd")), "nothing is left behind")

    def test_spec_dir_is_written_as_seen_from_the_project(self):
        write(self.root, "docs/spec/mtu.md", "- MTU-001: x\n")
        for spec_dir, expected in (("./specs", "specs"), ("specs/", "specs"), ("docs/../specs", "specs"),
                                   (os.path.join(self.root, "docs", "spec"), "docs/spec"), ("./new", "new")):
            with self.subTest(spec_dir=spec_dir):
                run = os.path.join(self.root, self.start("--goal", "g", "--mode", "locked", "--spec-dir", spec_dir)["run_dir"])
                self.assertEqual(tddlib.read_doc(os.path.join(run, "00-task.md"))["spec_dir"], expected)
                for path, rc in ((expected + "/mtu.md", 0), ("src/mtu.c", 2)):
                    r = run_script("guard_tests.py", root=self.root,
                                   stdin={"tool_name": "Write", "agent_type": "tdd-pipeline:designer",
                                          "tool_input": {"file_path": os.path.join(self.root, path)}})
                    self.assertEqual(r.returncode, rc, path + r.stderr)

    def test_spec_dir_outside_the_project_still_works(self):
        project = os.path.join(self.root, "project")
        write(project, "src/mtu.c", "int x;\n")
        r = run_script("state.py", ["start", "--goal", "g", "--spec-dir", "../specs"], root=project)
        self.assertEqual(r.returncode, 0, r.stderr)
        run = os.path.join(project, json.loads(r.stdout)["run_dir"])
        self.assertEqual(read(run, "spec-base/mtu.md"), "- MTU-001: x\n")
        self.assertEqual(json.loads(run_script("spec_trace.py", root=project).stdout)["uncovered"], ["MTU-001"])

    def test_bad_mode_is_rejected(self):
        r = run_script("state.py", ["start", "--goal", "x", "--mode", "fast"], root=self.root)
        self.assertNotEqual(r.returncode, 0)

    def test_second_start_gets_a_new_run(self):
        a = self.start("--goal", "a")["run_dir"]
        b = self.start("--goal", "b")["run_dir"]
        self.assertNotEqual(a, b)

    def test_phase_and_finish(self):
        run = os.path.join(self.root, self.start("--goal", "x", "--mode", "locked")["run_dir"])
        r = run_script("state.py", ["phase", "implement"], root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tddlib.read_phase(run), "implement")
        self.assertNotEqual(run_script("state.py", ["phase", "bogus"], root=self.root).returncode, 0)
        tddlib.write_doc(os.path.join(run, "03-tests.md"), {"red": "yes"})
        tddlib.write_doc(os.path.join(run, "05-test-result.md"), {"status": "pass", "round": 2})
        tddlib.write_doc(os.path.join(run, "06-code-review.md"), {"verdict": "ready"})
        tddlib.bump(run, "blocked_test_edits")
        r = run_script("state.py", ["finish"], root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("TDD RESULT status=pass red=yes rounds=2 blocked_test_edits=1 restored_test_files=0 "
                      "review=ready mode=locked", r.stdout)
        self.assertEqual(tddlib.read_phase(run), "done")
        self.assertIsNone(tddlib.active_run(self.root))

    def test_finish_blocked(self):
        run = os.path.join(self.root, self.start("--goal", "x")["run_dir"])
        r = run_script("state.py", ["finish", "--blocked", "design review asked for changes twice"], root=self.root)
        self.assertIn("status=blocked", r.stdout)
        self.assertEqual(tddlib.read_phase(run), "blocked")
        self.assertIn("design review", read(run, "blocked.md"))

    def test_status_shows_front_matter_only(self):
        run = os.path.join(self.root, self.start("--goal", "x")["run_dir"])
        tddlib.write_doc(os.path.join(run, "02-design-review.md"), {"verdict": "revise"}, "long body " * 50)
        r = run_script("state.py", ["status"], root=self.root)
        out = json.loads(r.stdout)
        self.assertEqual(out["docs"]["02-design-review.md"], {"verdict": "revise"})
        self.assertEqual(out["phase"], "design")

    def test_status_flags_commands_that_are_not_commands(self):
        run = os.path.join(self.root, self.start("--goal", "x")["run_dir"])
        tddlib.write_doc(os.path.join(run, "01-design.md"),
                         {"status": "ready", "build_command": "make", "test_command": "build lib/ then run the test"})
        out = json.loads(run_script("state.py", ["status"], root=self.root).stdout)
        self.assertEqual(len(out["problems"]), 1)
        self.assertIn("01-design.md test_command", out["problems"][0])

    def test_status_has_no_problems_for_real_commands(self):
        run = os.path.join(self.root, self.start("--goal", "x")["run_dir"])
        tddlib.write_doc(os.path.join(run, "01-design.md"), {"status": "ready", "test_command": "make test"})
        out = json.loads(run_script("state.py", ["status"], root=self.root).stdout)
        self.assertEqual(out["problems"], [])

    @unittest.skipUnless(HAVE_GIT, "needs git")
    def test_diff_includes_new_files_and_skips_tdd(self):
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.start("--goal", "x")
        self.assertIn(".tdd/", read(self.root, ".git/info/exclude"))
        write(self.root, "src/mtu.c", "int y;\n")
        write(self.root, "tests/test_mtu.c", "/* spec: MTU-001 */\n")
        with open(os.path.join(self.root, "a.out"), "wb") as f:
            f.write(b"\x7fELF\0\0")
        r = run_script("state.py", ["diff"], root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        patch = read(tddlib.current_run(self.root), "diff.patch")
        self.assertIn("+int y;", patch)
        self.assertIn("tests/test_mtu.c", patch)
        self.assertNotIn(".tdd/", patch)
        self.assertNotIn("a.out", patch)

    @unittest.skipUnless(HAVE_GIT, "needs git")
    def test_diff_after_the_review_keeps_the_reviewed_patch(self):
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        run = os.path.join(self.root, self.start("--goal", "x", "--mode", "reviewed")["run_dir"])
        write(self.root, "src/mtu.c", "int first;\n")
        run_script("state.py", ["diff"], root=self.root)
        tddlib.write_doc(os.path.join(run, "06-code-review.md"), {"verdict": "fix"})
        write(self.root, "src/mtu.c", "int second;\n")
        out = json.loads(run_script("state.py", ["diff"], root=self.root).stdout)
        self.assertTrue(out["diff"].endswith("diff-after-review.patch"))
        self.assertIn("+int first;", read(run, "diff.patch"))
        self.assertIn("+int second;", read(run, "diff-after-review.patch"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
