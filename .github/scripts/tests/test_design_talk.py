#!/usr/bin/env python3
"""Unit tests for design_talk.py. Standard library only, no network, no model: python3 -I this file."""
import csv
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import design_talk as d  # noqa: E402
import review_talk as rt  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def design(word):
    return "---\nstage: design\nstatus: ready\nfiles: [src/a.c]\n---\nCause: %s\nChange: x\n" % word


STORED, SECOND = design("the stored one"), design("the second one")
POINTS = "### 1\nsrc/a.c:2 is too small.\n### 2\nI just think so.\n### 3\noutside: the C standard, 7.20\n"
CLOSED = "### 1\nTaken back, src/a.c:1.\nopen: no\n"
STILL = "### 1\nStill wrong, src/a.c:1.\nopen: yes\n"
NAME = "case-a-1"


class Agents(unittest.TestCase):
    """Runs the real subprocess and parsing code against fixtures/fake_agent.py."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = tmp.name
        self.fake = os.path.join(self.t, "fake")
        os.makedirs(self.fake)
        for name in ("claude", "opencode"):
            shutil.copy(os.path.join(HERE, "fixtures", "fake_agent.py"), os.path.join(self.fake, name))
        self.material = self.make(NAME)
        env = {"PATH": self.fake + os.pathsep + os.environ["PATH"], "FAKE_DIR": self.fake,
               "CLAUDE_CODE_OAUTH_TOKEN": "tok-123", "GH_TOKEN": "gh-456"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ctx = rt.Ctx(os.path.join(self.t, "tmp"), cap=6.0, build=self.build, effort="high")
        self.out = os.path.join(self.t, "out")
        self.log = io.StringIO()

    def make(self, name):
        path = os.path.join(self.t, "material", name)
        write(os.path.join(path, "00-task.md"), "fix it\n")
        write(os.path.join(path, "01-design.md"), STORED)
        write(os.path.join(path, "diff.patch"), "the later change\n")
        write(os.path.join(path, "06-code-review.md"), "the old review\n")
        return path

    @staticmethod
    def build(name, dest):
        write(os.path.join(dest, "src", "a.c"), "int a;\nint limit;\n")

    def script(self, claude=None, opencode=None):
        for name, steps in (("claude", claude), ("opencode", opencode)):
            if steps is not None:
                write(os.path.join(self.fake, name + ".json"), json.dumps(steps))

    def calls(self, name=None):
        path = os.path.join(self.fake, "calls.jsonl")
        rows = [json.loads(line) for line in read(path).splitlines()] if os.path.exists(path) else []
        return [c for c in rows if name in (None, c["name"])]

    @staticmethod
    def claude_steps(trips=1, prefix="c", cost=0.1):
        talk = [{"text": POINTS, "session": prefix + "-talk", "cost": 0.05 * (n + 1)} for n in range(trips)]
        return talk + [{"text": design(w), "session": prefix + w, "cost": cost} for w in d.WAYS]

    @staticmethod
    def other_steps(*replies):
        return [{"text": SECOND, "session": "ses"}, {"text": POINTS, "session": "ses"}] + [
            {"text": r, "session": "ses"} for r in replies]

    def run_set(self, claude=None, opencode=None):
        self.script(claude or self.claude_steps(), opencode or self.other_steps(CLOSED))
        with redirect_stdout(self.log):
            return d.Set(self.ctx, self.material, 1, self.out).run()

    def finals(self):
        return self.calls("claude")[-3:]

    # what each side gets

    def test_the_other_model_designs_before_it_sees_the_stored_design(self):
        self.assertEqual(self.run_set()["status"], "ok")
        first, second = self.calls("opencode")[:2]
        self.assertNotIn("the stored one", first["prompt"])
        self.assertIn("the stored one", second["prompt"])
        self.assertNotIn("--session", first["argv"])
        self.assertEqual(second["argv"][second["argv"].index("--session") + 1], "ses")

    def test_the_last_words_are_the_same_in_all_three_ways(self):
        self.run_set()
        for c in self.finals():
            self.assertTrue(c["prompt"].startswith(d.FINAL_HEAD))
            self.assertTrue(c["prompt"].endswith(d.FINAL_TAIL))
            self.assertNotIn("--resume", c["argv"])
            self.assertEqual(c["argv"][c["argv"].index("--effort") + 1], "high")
            self.assertEqual(c["argv"][c["argv"].index("--tools") + 1], "Read,Grep,Glob")

    def test_only_the_material_differs(self):
        self.run_set()
        alone, merge, talk = (c["prompt"] for c in self.finals())
        for p in (alone, merge, talk):
            self.assertIn("the stored one", p)
        self.assertNotIn("the second one", alone)
        self.assertIn("the second one", merge)
        self.assertNotIn("said to each other", merge)
        self.assertIn("the second one", talk)
        self.assertIn("## Designer 2\n\n### 1\nsrc/a.c:2 is too small.", talk)
        self.assertIn("Taken back", talk)

    def test_agents_see_the_request_and_nothing_that_came_later(self):
        self.run_set()
        for c in self.calls():
            self.assertEqual(c["docs"], ["00-task.md"])
            self.assertNotIn("the later change", c["prompt"])
            self.assertNotIn("the old review", c["prompt"])

    def test_prompts_do_not_hint_at_the_answers_or_name_a_model(self):
        self.run_set()
        for c in self.calls():
            for word in ("65504", "65536", "send limit", "MSG_TRUNC", "header", "sndbuf"):
                self.assertNotIn(word.lower(), c["prompt"].lower())
            self.assertIsNone(rt.MODEL_NAMES.search(c["prompt"]))

    def test_only_claude_gets_the_token(self):
        self.run_set()
        self.assertEqual({tuple(c["secrets"]) for c in self.calls("opencode")}, {()})
        self.assertEqual({tuple(c["secrets"]) for c in self.calls("claude")}, {("CLAUDE_CODE_OAUTH_TOKEN",)})

    # the talk

    def test_talk_ends_when_nothing_is_open(self):
        self.assertEqual(self.run_set()["round_trips"], 1)
        self.assertEqual(len(self.calls("claude")), 4)

    def test_talk_stops_after_two_round_trips(self):
        row = self.run_set(self.claude_steps(2), self.other_steps(STILL, STILL))
        self.assertEqual((row["status"], row["round_trips"]), ("ok", 2))
        self.assertEqual(len(self.calls("opencode")), 4)
        again = self.calls("claude")[1]
        self.assertEqual(again["argv"][again["argv"].index("--resume") + 1], "c-talk")

    def test_a_reply_without_the_open_line_goes_on(self):
        row = self.run_set(self.claude_steps(2), self.other_steps("### 1\nsrc/a.c:1\n", CLOSED))
        self.assertEqual(row["round_trips"], 2)

    def test_points_without_evidence_are_marked_and_outside_facts_are_not(self):
        self.run_set()
        prompt = self.calls("claude")[0]["prompt"]
        self.assertIn("### 1\nsrc/a.c:2 is too small.", prompt)
        self.assertIn("### 2\n%s\nI just think so." % rt.NO_EVIDENCE, prompt)
        self.assertIn("### 3\noutside: the C standard", prompt)
        self.assertIn("### 2\n%s\n" % rt.NO_EVIDENCE, self.calls("opencode")[2]["prompt"])

    def test_outside_does_not_cover_for_a_place_that_is_not_there(self):
        text = "### 1\noutside: the kernel\nsrc/a.c:99 shows it\n"
        write(os.path.join(self.t, "w", "src", "a.c"), "int a;\n")
        self.assertIn(rt.NO_EVIDENCE, rt.tag_answers(text, os.path.join(self.t, "w"), [], also=d.OUTSIDE))

    def test_a_lost_session_ends_the_set(self):
        steps = self.other_steps(CLOSED)
        steps[1]["session"] = "ses-new"
        row = self.run_set(opencode=steps)
        self.assertEqual((row["status"], row["error"]), ("fail", "the other designer's session was not continued"))
        self.assertEqual(self.calls("claude"), [])

    # failures and money

    def test_no_final_design_is_paid_for_when_the_other_model_fails(self):
        for steps in ([{"no_output": True}], [{"text": "sorry"}]):
            with self.subTest(steps):
                shutil.rmtree(self.out, ignore_errors=True)
                self.assertEqual(self.run_set(opencode=steps + steps)["status"], "fail")
                self.assertEqual(self.calls("claude"), [])

    def test_a_final_without_a_design_fails_the_set(self):
        steps = self.claude_steps()
        steps[2]["text"] = "I would change the buffer."
        row = self.run_set(steps)
        self.assertEqual((row["status"], row["error"]), ("fail", "merge: no design at the end"))

    def test_costs_of_each_way(self):
        self.run_set(self.claude_steps(2), self.other_steps(STILL, CLOSED))
        cost = {w: json.loads(read(self.out, NAME, "1", w, "result.json"))["cost_usd"] for w in d.WAYS}
        self.assertEqual(cost, {"alone": 0.1, "merge": 0.1, "talk": 0.2})
        self.assertAlmostEqual(json.loads(read(self.out, NAME, "1", "result.json"))["cost_usd"], 0.4)
        self.assertAlmostEqual(self.ctx.spent(), 0.4)

    def test_stage_starts_no_set_it_may_not_finish(self):
        self.ctx.cap = 1.0
        todo = [self.make("case-a-%d" % n) for n in range(3)]
        self.script(self.claude_steps(prefix="a", cost=0.15) + self.claude_steps(prefix="b"), self.other_steps(CLOSED) * 2)
        with redirect_stdout(self.log):
            rows = d.stage(self.ctx, todo, 1, self.out, jobs=1)
        self.assertEqual(len(rows), 1)
        self.assertIn("SKIPPED case-a-1 rep=1 (cost cap)", self.log.getvalue())

    def test_stage_stops_at_the_free_limit_only(self):
        todo = [self.make("case-a-%d" % n) for n in range(2)]
        for message, calls in (("Free usage limit reached", 1), ("socket closed", 2)):
            with self.subTest(message):
                shutil.rmtree(self.out, ignore_errors=True)
                failed = {"text": "", "session": None, "tokens": {}, "seconds": 1, "tools": [], "raw": "", "stderr": "",
                          "error": "opencode: " + message}
                with mock.patch.object(rt, "ask_other", return_value=failed) as ask, redirect_stdout(self.log):
                    d.stage(self.ctx, todo, 1, self.out, jobs=1)
                self.assertEqual(ask.call_count, calls)

    def test_token_never_reaches_the_saved_files(self):
        steps = self.claude_steps()
        steps[1]["text"] += "tok-123\n"
        self.run_set(steps)
        for path, _, files in os.walk(self.out):
            for name in files:
                self.assertNotIn("tok-123", read(path, name), name)

    # grading

    def test_blind_shows_finished_sets_without_way_or_model(self):
        steps = self.claude_steps()
        steps[1]["text"] = design("Claude and opencode agree")
        self.run_set(steps)
        with redirect_stdout(self.log):
            d.Set(self.ctx, self.make("case-b-2"), 1, self.out)
            self.script(opencode=[{"no_output": True}] * 9)
            d.Set(self.ctx, self.material, 2, self.out).run()
            self.assertEqual(d.blind(self.out), 3)
        folder = os.path.join(self.out, "blind")
        sheets = "".join(read(folder, n) for n in os.listdir(folder) if n.endswith(".md"))
        self.assertIsNone(rt.MODEL_NAMES.search(sheets))
        self.assertIn("[model] and [model] agree", sheets)
        self.assertNotIn(NAME, sheets)
        self.assertEqual(sorted(json.loads(read(folder, "key.json"))), ["101", "102", "103"])
        with self.assertRaises(d.TalkError):
            d.blind(self.out)

    def test_numbers_of_a_set_run_again_do_not_meet_the_first(self):
        self.run_set()
        with redirect_stdout(self.log):
            d.blind(self.out, again=True)
        self.assertEqual(sorted(json.loads(read(self.out, "blind", "key.json"))), ["1b01", "1b02", "1b03"])

    def test_grades_find_their_design(self):
        self.run_set()
        with redirect_stdout(self.log):
            d.blind(self.out)
        key = json.loads(read(self.out, "blind", "key.json"))
        sheet = os.path.join(self.t, "design.csv")
        with open(sheet, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(d.GRADES)
            w.writerows([n, "y" if v["arm"] == "talk" else "n", 1 if v["arm"] == "alone" else 0, ""] for n, v in key.items())
        with redirect_stdout(self.log):
            m = d.summary(self.out, sheet)
        self.assertEqual([m[w]["filled"] for w in d.WAYS], [0, 0, 1])
        self.assertEqual([m[w]["wrong"] for w in d.WAYS], [1, 0, 0])
        self.assertIn("DECISION incomplete", self.log.getvalue())

    def test_a_set_run_again_counts_once(self):
        def row(folder, status):
            write(os.path.join(self.out, folder, NAME, "1", "result.json"),
                  json.dumps({"arm": "set", "name": NAME, "rep": 1, "status": status}))
        row("first", "fail")
        row("second", "ok")
        self.assertEqual(d.sets(self.out)[(NAME, 1)]["set"][1]["status"], "ok")
        row("third", "ok")
        with self.assertRaises(d.TalkError):
            d.sets(self.out)


class Decision(unittest.TestCase):
    def test_rows_of_the_spec_in_order(self):
        def m(alone, merge, talk, finished=8, **more):
            out = {"rounds": 2, "finished": finished, "graded": True}
            for way, (filled, wrong, cost) in zip(d.WAYS, (alone, merge, talk)):
                out[way] = {"filled": filled, "wrong": wrong, "cost": cost}
            return dict(out, **more)
        flat = (2, 1, 1.3)
        for want, got in (
                ("incomplete", m(flat, flat, (8, 0, 2), rounds=1)),
                ("incomplete", m(flat, flat, (8, 0, 2), graded=False)),
                ("no-conclusion", m(flat, flat, (8, 0, 2), finished=5)),
                ("talk", m(flat, flat, (6, 0, 2), finished=6)),  # the cost cap kept two sets from starting
                ("talk", m(flat, (4, 1, 1.3), (6, 1, 3.7))),
                ("merge", m(flat, (4, 1, 1.3), (5, 0, 2))),
                ("merge", m(flat, (4, 1, 1.3), (6, 2, 2))),
                ("merge", m(flat, (4, 1, 1.3), (6, 1, 3.8))),
                ("stop", m(flat, (4, 2, 1.3), (5, 1, 2))),
                ("stop", m(flat, (3, 1, 1.3), (4, 1, 2)))):
            self.assertEqual(d.decide(got), want)


class Designs(unittest.TestCase):
    def test_the_design_is_taken_out_of_a_reply(self):
        for text in (STORED, "Here it is.\n\n" + STORED, "```\n" + STORED + "```\n", "ok\n```markdown\n" + STORED + "```"):
            self.assertEqual(d.clean_design(text), STORED)

    def test_a_code_block_inside_the_design_stays(self):
        text = STORED + "\n```c\nint a;\n```\n"
        self.assertEqual(d.clean_design(text), text)
        self.assertEqual(d.clean_design("```\n" + text + "```\n"), text)

    def test_no_design(self):
        for text in ("", "I would raise the limit.", "---\nverdict: ready\n---\n", "---\nstage: design\n"):
            self.assertIsNone(d.clean_design(text))


class Repo(unittest.TestCase):
    def test_the_four_designs_with_a_gap(self):
        self.assertEqual(len(d.RUNS), 4)
        self.assertEqual({rt.RUNS[r][0] for r in d.RUNS}, {"iproute2-flush-large-route", "iproute2-unpadded-last-message"})

    def test_cap_is_the_one_in_the_spec(self):
        spec = read(rt.tdd_case.ROOT, "docs", "specs", "SPEC-007-design-talk.md")
        self.assertIn("모두 %d달러어치" % d.TOTAL_CAP, spec)

    @unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "needs git and bash")
    def test_probe_case_is_laid_out_without_the_fix(self):
        with tempfile.TemporaryDirectory() as t:
            dest = os.path.join(t, "code")
            d.build_base("/x/mtu-trailing-chars-probe", dest)
            self.assertIn("strtol", read(dest, "src", "mtu.c"))
            self.assertTrue(os.path.isfile(os.path.join(dest, "specs", "mtu.md")))
            self.assertIn("parse_mtu", d.PROBE_DESIGN)


if __name__ == "__main__":
    unittest.main()
