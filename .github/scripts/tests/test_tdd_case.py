#!/usr/bin/env python3
"""Unit tests for tdd_case.py. Standard library only: python3 -I this file.

The self-written mtu case is built and checked for real (needs bash, cc, make, ar and git; skipped
otherwise). The public-project cases need the network and are checked by tdd-pipeline-run.yml."""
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

import tdd_case as t  # noqa: E402

CASES = os.path.join(t.ROOT, "plugins", "tdd-pipeline", "cases")
MTU = os.path.join(CASES, "mtu-trailing-chars")
TOOLS = all(shutil.which(x) for x in ("bash", "cc", "make", "ar", "git"))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class LoadCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.case = self.tmp.name
        write(os.path.join(self.case, "prompt.md"), "task\n")
        write(os.path.join(self.case, "hidden", "t.c"), "int main(void){return 0;}\n")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, data):
        write(os.path.join(self.case, "case.json"), json.dumps(data))

    def test_every_case_in_the_repo_loads(self):
        names = sorted(os.listdir(CASES))
        self.assertIn("mtu-trailing-chars", names)
        for name in names:
            with self.subTest(case=name):
                t.load_case(os.path.join(CASES, name))

    def test_rejects_short_hash_and_other_hosts(self):
        good = {"repo": "https://github.com/a/b", "parent": "a" * 40, "fix": "b" * 40,
                "hidden": {"build": "true", "run": "true"}}
        self.put(good)
        t.load_case(self.case)
        for key, value in (("parent", "abc123"), ("repo", "https://example.com/a/b"),
                           ("repo", "https://github.com/a/b;rm")):
            bad = dict(good, **{key: value})
            self.put(bad)
            with self.subTest(key=key, value=value), self.assertRaises(t.CaseError):
                t.load_case(self.case)

    def test_rejects_scaffold_outside_the_repo_and_missing_hidden_commands(self):
        self.put({"scaffold": "../x.sh", "fix_patch": "f", "hidden": {"build": "true", "run": "true"}})
        with self.assertRaises(t.CaseError):
            t.load_case(self.case)
        self.put({"repo": "https://github.com/a/b", "parent": "a" * 40, "fix": "b" * 40, "hidden": {"build": "true"}})
        with self.assertRaises(t.CaseError):
            t.load_case(self.case)


@unittest.skipUnless(TOOLS, "needs bash, cc, make, ar and git")
class MtuCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = os.path.join(self.tmp.name, "work")

    def tearDown(self):
        self.tmp.cleanup()

    def test_verify_fails_on_parent_and_passes_on_fix(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertTrue(t.verify(MTU))
        self.assertIn("VERIFY case=mtu-trailing-chars parent=fail fix=pass ok", out.getvalue())

    def test_prepare_refuses_a_folder_with_files(self):
        write(os.path.join(self.work, "x"), "x")
        with self.assertRaises(t.CaseError):
            t.prepare(MTU, self.work)

    def test_hidden_leaves_git_and_tdd_out_and_keeps_the_work_folder(self):
        t.prepare(MTU, self.work)
        write(os.path.join(self.work, ".tdd", "mode"), "locked\n")
        keep = os.path.join(self.tmp.name, "h")
        status, _ = t.hidden(MTU, self.work, keep=keep)
        self.assertEqual(status, "fail")
        self.assertFalse(os.path.exists(os.path.join(keep, "src", ".git")))
        self.assertFalse(os.path.exists(os.path.join(keep, "src", ".tdd")))
        self.assertTrue(os.path.isfile(os.path.join(keep, "src", ".hidden", "test_mtu_hidden.c")))
        self.assertFalse(os.path.exists(os.path.join(self.work, ".hidden")))

    def test_rebuild_gives_the_parent_with_the_patch(self):
        t.rebuild(MTU, os.path.join(MTU, "fix.patch"), self.work)
        self.assertEqual(t.hidden(MTU, self.work, keep=os.path.join(self.tmp.name, "h"))[0], "pass")
        self.assertEqual(t.changes(self.work, self.work)[0], [])
        empty = os.path.join(self.tmp.name, "empty.patch")
        write(empty, "")
        other = os.path.join(self.tmp.name, "other")
        t.rebuild(MTU, empty, other)
        self.assertEqual(t.hidden(MTU, other, keep=os.path.join(self.tmp.name, "h2"))[0], "fail")
        with self.assertRaises(t.CaseError):
            t.rebuild(MTU, os.path.join(self.tmp.name, "none.patch"), os.path.join(self.tmp.name, "third"))

    def test_changes_lists_edits_new_files_and_skips_ignored_and_tdd(self):
        t.prepare(MTU, self.work)
        base = os.path.join(self.tmp.name, "base")
        t.prepare(MTU, base)
        with open(os.path.join(self.work, "src", "mtu.c"), "a", encoding="utf-8") as f:
            f.write("/* changed */\n")
        os.unlink(os.path.join(self.work, "specs", "mtu.md"))
        write(os.path.join(self.work, "tests", "test_new.c"), "int main(void){return 0;}\n")
        write(os.path.join(self.work, "build", "libmtu.a"), "ignored by .gitignore\n")
        write(os.path.join(self.work, ".tdd", "r", "01-design.md"), "x\n")
        found, diff = t.changes(base, self.work)
        self.assertEqual(sorted(found), [("A", "tests/test_new.c"), ("D", "specs/mtu.md"), ("M", "src/mtu.c")])
        self.assertIn("+/* changed */", diff)
        self.assertIn("--- /dev/null", diff)

    def test_hidden_reports_a_build_error(self):
        t.prepare(MTU, self.work)
        write(os.path.join(self.work, "src", "mtu.c"), "this is not C\n")
        status, out = t.hidden(MTU, self.work, keep=os.path.join(self.tmp.name, "h"))
        self.assertEqual(status, "build-error")
        self.assertIn("make", out)


class Report(unittest.TestCase):
    def stream(self, events):
        f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
        with f:
            f.write("not json\n")
            for ev in events:
                f.write(json.dumps(ev) + "\n")
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_summary_from_a_finished_run(self):
        line = ("TDD RESULT status=pass red=yes rounds=1 blocked_test_edits=0 restored_test_files=0 "
                "review=ready mode=locked")
        events = [
            {"type": "system", "subtype": "init"},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Agent", "input": {"subagent_type": "tdd-pipeline:designer"}},
                {"type": "text", "text": "x"}]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Agent", "input": {"subagent_type": "tdd-pipeline:implementer"}}]}},
            {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.234,
             "num_turns": 30, "duration_ms": 600400, "permission_denials": [{"tool_name": "Edit"}],
             "result": "`%s`\nFixed parse_mtu." % line,
             "modelUsage": {"claude-sonnet-5-5": {"inputTokens": 10, "outputTokens": 20,
                                                  "cacheReadInputTokens": 30, "cacheCreationInputTokens": 40,
                                                  "costUSD": 1.2}}},
        ]
        s = t.summarize(t.read_stream(self.stream(events)))
        self.assertEqual(s["tdd_result"], line)
        self.assertEqual(t.tdd_fields(s["tdd_result"])["red"], "yes")
        self.assertEqual(s["agents"], ["tdd-pipeline:designer", "tdd-pipeline:implementer"])
        self.assertEqual(s["permission_denials"], 1)
        self.assertEqual(s["duration_s"], 600)
        self.assertEqual(s["tokens"]["claude-sonnet-5-5"]["cache_write"], 40)
        md = t.report_md(s, "mtu-trailing-chars", "locked")
        self.assertIn("| cost | $1.23 |", md)
        self.assertIn("| TDD RESULT | %s |" % line, md)

    def test_turns_and_time_add_up_over_several_results(self):
        first = {"type": "result", "num_turns": 9, "duration_ms": 60000, "total_cost_usd": 0.2, "result": "waiting"}
        last = {"type": "result", "num_turns": 2, "duration_ms": 11000, "total_cost_usd": 0.43,
                "result": "TDD RESULT status=pass red=yes"}
        s = t.summarize([first, last])
        self.assertEqual((s["turns"], s["duration_s"], s["cost_usd"]), (11, 71, 0.43))

    def test_run_that_never_finished(self):
        s = t.summarize(t.read_stream(self.stream([{"type": "system"}])))
        self.assertFalse(s["found_result"])
        self.assertIn("no result event", t.report_md(s))


if __name__ == "__main__":
    unittest.main()
