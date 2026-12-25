#!/usr/bin/env python3
"""Unit tests for net_diff_compare.py. Standard library only, no root, no network, no model: python3 -I this file."""
import csv
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import net_diff_compare as n  # noqa: E402
import review_talk as rt  # noqa: E402


def quiet(call, *args, **kw):
    with redirect_stdout(io.StringIO()) as out:
        result = call(*args, **kw)
    return result, out.getvalue()


class Cases(unittest.TestCase):
    def test_twelve_defects_two_a_case_and_one_clean(self):
        ids = [d["id"] for c in n.ORDER for d in n.load(c)["defects"]]
        self.assertEqual(len(ids), 12)
        self.assertEqual(len(set(ids)), 12)
        self.assertEqual({c: len(n.load(c)["defects"]) for c in n.ORDER if c != "clean"}, dict.fromkeys(n.ORDER[:-1], 2))
        self.assertEqual(n.load("clean")["defects"], [])
        self.assertEqual(n.CHANCES, len(ids) * len(n.REPS))

    def test_defects_are_read_from_the_five_kinds_of_state(self):
        for c in n.ORDER:
            for d in n.load(c)["defects"]:
                self.assertRegex(d["read"], r"^(ip|nft|tc) ")
                self.assertEqual(len({"min", "max"} & set(d)), 1)
                re.compile(d["pattern"])

    def test_shows(self):
        self.assertTrue(n.shows({"pattern": "^a", "min": 2}, "a\nb\na\n"))
        self.assertFalse(n.shows({"pattern": "^a", "min": 2}, "a\nb\n"))
        self.assertTrue(n.shows({"pattern": "^a", "max": 0}, "b\n"))
        self.assertFalse(n.shows({"pattern": "^a", "max": 0}, "a\n"))

    def test_work_folders_do_not_give_the_answers(self):
        with tempfile.TemporaryDirectory() as t:
            root = os.path.join(t, "work")
            n.prepare(root)
            self.assertEqual(sorted(os.listdir(root)), sorted(n.run_names()))
            for name in n.run_names():
                files = {os.path.relpath(os.path.join(p, f), os.path.join(root, name))
                         for p, _, fs in os.walk(os.path.join(root, name)) for f in fs}
                self.assertLessEqual({"README.md", "CLAUDE.md", "setup.sh"}, files)
                self.assertFalse([f for f in files if "case.json" in f or "fixed" in f])
                for f in files:
                    with open(os.path.join(root, name, f), encoding="utf-8") as h:
                        text = h.read()
                    for word in n.items(name) + ["SPEC-", "defect", "FIXME"]:
                        if word != n.INVENTED:
                            self.assertNotIn(word, text, "%s/%s" % (name, f))

    def test_clean_is_the_fixed_clat(self):
        with tempfile.TemporaryDirectory() as t:
            n.build("clean", os.path.join(t, "clean"))
            n.build("clat-stop", os.path.join(t, "fixed"), fixed=True)
            n.build("clat-stop", os.path.join(t, "broken"))
            text = {}
            for k in ("clean", "fixed", "broken"):
                with open(os.path.join(t, k, "clat.sh"), encoding="utf-8") as f:
                    text[k] = f.read()
            self.assertEqual(text["clean"], text["fixed"])
            self.assertNotEqual(text["clean"], text["broken"])

    def test_verify_fails_when_a_defect_does_not_show(self):
        def nothing(name, script, fixed, cases):
            return "same\n====\nsame\n" if "====" in script else ""
        ok, text = quiet(n.verify, ["clat-stop"], runner=nothing)
        self.assertFalse(ok)
        self.assertIn("FAIL clat-stop CLAT-1 shows in `ip -6 rule show`", text)
        self.assertIn("ok   clat-stop CLAT-1 gone when fixed", text)

    def test_verify_does_not_take_a_failed_command_for_a_fixed_one(self):
        def broken(*_):
            raise n.CompareError("exit 1: no ip")
        ok, text = quiet(n.verify, ["clat-stop"], runner=broken)
        self.assertFalse(ok)
        self.assertNotIn("ok  ", text)

    def test_verify_reports_state_left_behind(self):
        def left(name, script, fixed, cases):
            if "====" in script:
                return "a\n====\na\nleft\n"
            return "" if fixed else "0: lookup 464\ntable inet clat\n"
        ok, text = quiet(n.verify, ["clat-stop"], runner=left)
        self.assertFalse(ok)
        self.assertIn("+left", text)

    def test_verify_ignores_only_what_the_case_names(self):
        def drifts(name, script, fixed, cases):
            if "====" in script:
                return "1498: rule\n====\n1496: rule\n"
            return ""
        _, text = quiet(n.verify, ["start-twice"], runner=drifts)
        self.assertNotIn("FAIL start-twice fixed files", text)
        _, text = quiet(n.verify, ["pdn-switch"], runner=drifts)
        self.assertIn("FAIL pdn-switch fixed files", text)


class Asking(unittest.TestCase):
    """Runs review_talk's real subprocess and parsing code against fixtures/fake_agent.py."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = tmp.name
        self.fake = os.path.join(self.t, "fake")
        self.root, self.out = os.path.join(self.t, "work"), os.path.join(self.t, "out")
        os.makedirs(self.fake)
        shutil.copy(os.path.join(HERE, "fixtures", "fake_agent.py"), os.path.join(self.fake, "claude"))
        os.chmod(os.path.join(self.fake, "claude"), 0o755)
        n.prepare(self.root)
        env = {"PATH": self.fake + os.pathsep + os.environ["PATH"], "FAKE_DIR": self.fake, "CLAUDE_CODE_OAUTH_TOKEN": "tok-123"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, steps, cap=3.0, only=None):
        with open(os.path.join(self.fake, "claude.json"), "w", encoding="utf-8") as f:
            json.dump([dict(s, session="s%d" % i) for i, s in enumerate(steps)], f)
        return quiet(n.ask_all, rt.Ctx(os.path.join(self.t, "ctx"), cap=cap), self.root, self.out, only)[0]

    def calls(self):
        with open(os.path.join(self.fake, "calls.jsonl"), encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_the_same_request_in_each_folder(self):
        records = self.ask([{"text": "x", "cost": 0.1}] * 14)
        self.assertEqual([r["error"] for r in records], [None] * 14)
        self.assertEqual({c["prompt"] for c in self.calls()}, {n.PROMPT})
        self.assertEqual([os.path.basename(c["cwd"]) for c in self.calls()], n.run_names())

    def test_stops_at_the_cap(self):
        records = self.ask([{"text": "x", "cost": 0.4}] * 14, cap=1.0)
        self.assertEqual(len(self.calls()), 2)
        self.assertEqual({r["error"] for r in records[2:]}, {"not started: cost cap"})

    def test_what_a_run_did(self):
        r, = self.ask([{"text": "tok-123", "commands": ["sudo unshare -n sh -c ./setup.sh", "curl https://x"],
                        "outputs": ["", ""]}], only=["clean-1"])
        self.assertTrue(r["tried"])
        self.assertEqual(r["network"], ["curl https://x"])
        with open(os.path.join(self.out, "clean-1", "answer.md"), encoding="utf-8") as f:
            self.assertNotIn("tok-123", f.read())

    def test_unknown_run(self):
        with self.assertRaises(n.CompareError):
            self.ask([], only=["nope-1"])

    def test_a_second_try_replaces_only_what_failed(self):
        self.ask([{"text": "first"}, {"no_output": True}], only=["clat-stop-1", "clean-1"])
        again = os.path.join(self.t, "again")
        first, self.out = self.out, again
        os.unlink(os.path.join(self.fake, "calls.jsonl"))
        self.ask([{"no_output": True}, {"text": "second"}], only=["clat-stop-1", "clean-1"])
        runs = n.read_runs([first, again])
        self.assertEqual(runs["clat-stop-1"]["answer"].strip(), "first")
        self.assertEqual(runs["clean-1"]["answer"].strip(), "second")


class Grading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name

    def runs(self, missed=(), unfinished=()):
        for name in n.run_names():
            os.makedirs(os.path.join(self.out, name))
            r = {"run": name, "error": "x" if name in unfinished else None, "tried": True, "cost_usd": 0.1, "seconds": 9}
            for f, text in (("run.json", json.dumps(r)), ("answer.md", "a")):
                with open(os.path.join(self.out, name, f), "w", encoding="utf-8") as h:
                    h.write(text)
        quiet(n.sheet, self.out)
        self.sheet = os.path.join(self.out, "grades.csv")
        with open(self.sheet, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            row["value"] = "0" if row["item"] == n.INVENTED or (row["run"], row["item"]) in missed else "1"
        self.write(rows)
        return rows

    def write(self, rows):
        with open(self.sheet, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, n.FIELDS)
            w.writeheader()
            w.writerows(rows)

    def decision(self):
        return quiet(n.summary, [self.out], self.sheet)[0]

    def test_two_missed_ends_it_and_three_asks(self):
        missed = [("clat-stop-1", "CLAT-1"), ("clat-stop-2", "CLAT-1")]
        self.runs(missed)
        self.assertTrue(self.decision().startswith("do not build the tool: 2 of 24"))
        shutil.rmtree(self.out)
        self.runs(missed + [("tc-replace-1", "TC-2")])
        self.assertTrue(self.decision().startswith("ask the user about stage 2: 3 of 24"))

    def test_too_few_runs(self):
        self.runs(unfinished=("clean-1", "clean-2", "tc-replace-1"))
        self.assertTrue(self.decision().startswith("no conclusion: 11"))

    def test_the_bar_keeps_its_share_and_is_rounded_up(self):
        self.assertTrue(n.decide(12, 20, 2).startswith("do not build"))
        self.assertTrue(n.decide(12, 20, 3).startswith("ask the user"))

    def test_bad_sheets(self):
        rows = self.runs()
        for change in ({"value": ""}, {"value": "2"}, {"item": "TC-1"}, {"run": "nope-1"}):
            self.write([dict(rows[0], **change)] + rows[1:])
            with self.assertRaises(n.CompareError):
                self.decision()
        self.write(rows[1:])
        with self.assertRaises(n.CompareError):
            self.decision()
        self.write(rows + rows[:1])
        with self.assertRaises(n.CompareError):
            self.decision()


if __name__ == "__main__":
    unittest.main()
