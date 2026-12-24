#!/usr/bin/env python3
"""Unit tests for review_talk.py. Standard library only, no network, no model: python3 -I this file."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import review_talk as r  # noqa: E402

RUNS = {"1": ("case-a", "fail"), "2": ("case-b", "pass")}
TOOLS = all(shutil.which(x) for x in ("bash", "cc", "make", "ar", "git"))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class Material(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runs = os.path.join(self.tmp.name, "runs")
        self.out = os.path.join(self.tmp.name, "out")
        for run in RUNS:
            self.run_folder(run)

    def run_folder(self, run):
        d = os.path.join(self.runs, run, "tdd", "20261222-1")
        for name in ("00-task.md", "01-design.md", "diff.patch"):
            write(os.path.join(d, name), "%s of %s\n" % (name, run))
        for name in ("03-tests.md", "04-impl.md", "06-code-review.md", "diff-after-review.patch"):
            write(os.path.join(d, name), "the old review said: line 42\n")
        return d

    def go(self, scorer):
        buf = io.StringIO()
        with redirect_stdout(buf):
            ok = r.material(self.runs, self.out, RUNS, "/cases", scorer)
        with open(os.path.join(self.out, "material.json"), encoding="utf-8") as f:
            return ok, buf.getvalue(), json.load(f)["runs"]

    @staticmethod
    def as_expected(case_dir, patch):
        return ("fail" if case_dir.endswith("case-a") else "pass"), "tail"

    def test_keeps_only_what_an_agent_may_see(self):
        ok, text, rows = self.go(self.as_expected)
        self.assertTrue(ok, text)
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "case-a-1"))), ["00-task.md", "01-design.md", "diff.patch"])
        for path, _, files in os.walk(self.out):
            for name in files:
                with open(os.path.join(path, name), encoding="utf-8") as f:
                    self.assertNotIn("old review", f.read())
        self.assertEqual([x["status"] for x in rows], ["fail", "pass"])

    def test_unexpected_score_fails(self):
        ok, text, _ = self.go(lambda c, p: ("pass", ""))
        self.assertFalse(ok)
        self.assertIn("run=1 case=case-a expected=fail status=pass design_marks=0 BAD", text)

    def test_build_error_is_not_the_expected_failure(self):
        ok, _, rows = self.go(lambda c, p: ("build-error", ""))
        self.assertFalse(ok)
        self.assertFalse(rows[0]["ok"])

    def test_missing_run_is_reported_and_the_rest_goes_on(self):
        shutil.rmtree(os.path.join(self.runs, "1"))
        ok, text, rows = self.go(self.as_expected)
        self.assertFalse(ok)
        self.assertIn("found 0", rows[0]["error"])
        self.assertTrue(rows[1]["ok"], text)

    def test_two_run_folders_are_refused(self):
        write(os.path.join(self.runs, "1", "tdd", "other", "diff.patch"), "x\n")
        ok, _, rows = self.go(self.as_expected)
        self.assertFalse(ok)
        self.assertIn("found 2", rows[0]["error"])

    def test_link_is_refused(self):
        d = os.path.join(self.runs, "1", "tdd", "20261222-1")
        os.remove(os.path.join(d, "01-design.md"))
        os.symlink("/etc/hostname", os.path.join(d, "01-design.md"))
        ok, _, rows = self.go(self.as_expected)
        self.assertFalse(ok)
        self.assertIn("not a regular file", rows[0]["error"])

    def test_empty_diff_is_refused(self):
        write(os.path.join(self.runs, "1", "tdd", "20261222-1", "diff.patch"), "\n")
        ok, _, rows = self.go(self.as_expected)
        self.assertFalse(ok)
        self.assertIn("empty diff.patch", rows[0]["error"])

    def test_design_that_mentions_the_review_is_flagged(self):
        write(os.path.join(self.runs, "2", "tdd", "20261222-1", "01-design.md"), "plan\nchanged after review: 61440\n")
        ok, text, _ = self.go(self.as_expected)
        self.assertFalse(ok)
        self.assertIn("01-design.md:2: changed after review", text)

    def test_output_folder_must_be_empty(self):
        write(os.path.join(self.out, "old"), "x")
        with self.assertRaises(r.TalkError):
            r.material(self.runs, self.out, RUNS, "/cases", self.as_expected)


class Repo(unittest.TestCase):
    def test_runs_name_cases_in_the_repo(self):
        self.assertEqual(len(r.RUNS), 8)
        for case, expected in r.RUNS.values():
            r.tdd_case.load_case(os.path.join(r.CASES, case))
            self.assertIn(expected, ("fail", "pass"))
        self.assertEqual(sorted(e for _, e in r.RUNS.values()), ["fail"] * 4 + ["pass"] * 4)

    @unittest.skipUnless(TOOLS, "needs bash, cc, make, ar and git")
    def test_real_score_of_the_self_written_case(self):
        case = os.path.join(r.CASES, "mtu-trailing-chars")
        self.assertEqual(r.score(case, os.path.join(case, "fix.patch"))[0], "pass")
        with tempfile.NamedTemporaryFile("w", suffix=".patch") as f:
            f.write("diff --git a/note.txt b/note.txt\nnew file mode 100644\n--- /dev/null\n+++ b/note.txt\n@@ -0,0 +1 @@\n+x\n")
            f.flush()
            self.assertEqual(r.score(case, f.name)[0], "fail")


if __name__ == "__main__":
    unittest.main()
