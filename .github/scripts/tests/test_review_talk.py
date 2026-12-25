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
from unittest import mock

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


REVIEW = """I read the change.

---
verdict: fix
---
- src/a.c:2 \u2014 REQ-001 \u2014 wrong limit \u2014 lower it
assumptions:
- the kernel accepts one message of this size
"""
READY = "---\nverdict: ready\n---\n"
ANSWER = """### 1
Right, src/a.c:2 has the limit.
### 2
I believe so.
"""


class Agents(unittest.TestCase):
    """Runs the real subprocess and parsing code against fixtures/fake_agent.py."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.tmp.name
        self.fake = os.path.join(t, "fake")
        os.makedirs(self.fake)
        for name in ("claude", "opencode"):
            shutil.copy(os.path.join(HERE, "fixtures", "fake_agent.py"), os.path.join(self.fake, name))
        self.material = os.path.join(t, "case-a-1")
        for name in r.KEEP:
            write(os.path.join(self.material, name), name + "\n")
        write(os.path.join(self.material, "06-code-review.md"), "the old review\n")
        env = {"PATH": self.fake + os.pathsep + os.environ["PATH"], "FAKE_DIR": self.fake,
               "CLAUDE_CODE_OAUTH_TOKEN": "tok-123", "GH_TOKEN": "gh-456", "OPENCODE_API_KEY": "k"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ctx = r.Ctx(os.path.join(t, "tmp"), cap=4.0, build=self.build)
        self.out = os.path.join(t, "out")

    @staticmethod
    def build(name, dest):
        write(os.path.join(dest, "src", "a.c"), "int a;\nint limit;\n")

    def script(self, **steps):
        for name, replies in steps.items():
            write(os.path.join(self.fake, name + ".json"), json.dumps(replies))

    def calls(self, name=None):
        path = os.path.join(self.fake, "calls.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f]
        return [c for c in rows if name in (None, c["name"])]

    def review(self, by="other", rep=1):
        return r.review(self.ctx, by, self.material, os.path.join(self.out, "case-a-1", str(rep), by), rep)

    def talk(self):
        return r.talk(self.ctx, os.path.join(self.out, "case-a-1", "1", "other"))

    # one-way review

    def test_both_reviewers_get_the_same_words(self):
        self.script(claude=[{"text": REVIEW}], opencode=[{"text": REVIEW}])
        self.assertEqual(self.review("claude")["status"], "ok")
        self.assertEqual(self.review("other")["status"], "ok")
        a, b = self.calls()
        self.assertEqual(a["prompt"], b["prompt"])
        self.assertIn("could not confirm", a["prompt"])

    def test_reviewer_sees_only_the_request_and_the_diff(self):
        self.script(opencode=[{"text": REVIEW}])
        self.review()
        self.assertEqual(self.calls()[0]["docs"], ["00-task.md", "diff.patch"])

    def test_only_claude_gets_the_token(self):
        self.script(claude=[{"text": REVIEW}], opencode=[{"text": REVIEW}])
        self.review("claude")
        self.review("other")
        self.assertEqual(self.calls("claude")[0]["secrets"], ["CLAUDE_CODE_OAUTH_TOKEN"])
        self.assertEqual(self.calls("opencode")[0]["secrets"], [])

    def test_token_never_reaches_the_saved_files(self):
        self.script(claude=[{"text": REVIEW + "tok-123"}])
        self.review("claude")
        for path, _, files in os.walk(self.out):
            for name in files:
                with open(os.path.join(path, name), encoding="utf-8") as f:
                    self.assertNotIn("tok-123", f.read(), name)

    def test_review_is_the_last_message_with_tokens_added_up(self):
        self.script(opencode=[{"text": REVIEW}])
        row = self.review()
        with open(os.path.join(self.out, "case-a-1", "1", "other", "review.md"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), REVIEW.strip())
        self.assertEqual(row["tokens"], {"in": 20, "out": 10, "reasoning": 2, "cache_read": 4, "cache_write": 0})

    def test_failed_reviews_are_marked(self):
        self.script(opencode=[{"no_output": True}, {"text": ""}, {"text": REVIEW, "is_error": True, "rc": 1}])
        for rep in (1, 2, 3):
            self.assertEqual(self.review(rep=rep)["status"], "fail")

    def test_reviewer_that_ran_a_blocked_tool_is_marked(self):
        self.script(opencode=[{"text": REVIEW, "tools": [["read", "completed"], ["shell", "completed"]]}])
        row = self.review()
        self.assertEqual((row["status"], row["error"]), ("fail", "used a blocked tool: shell"))

    # the talk

    def test_talk_stops_after_two_round_trips(self):
        more = "## Questions\n1. why?\n"
        self.script(opencode=[{"text": REVIEW}, {"text": more}, {"text": READY}],
                    claude=[{"text": ANSWER, "cost": 0.1}, {"text": ANSWER, "cost": 0.15}])
        self.review()
        row = self.talk()
        self.assertEqual((row["status"], row["round_trips"]), ("ok", 2))
        self.assertEqual(len(self.calls("claude")), 2)
        self.assertIn("## Questions", self.calls("opencode")[1]["prompt"])
        self.assertNotIn("## Questions", self.calls("opencode")[2]["prompt"])
        with open(os.path.join(self.out, "case-a-1", "1", "talk", "review.md"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), READY.strip())

    def test_asking_a_third_time_is_no_conclusion(self):
        more = "## Questions\n1. why?\n"
        self.script(opencode=[{"text": REVIEW}, {"text": more}, {"text": more}], claude=[{"text": ANSWER}] * 3)
        self.review()
        row = self.talk()
        self.assertEqual((row["status"], row["error"]), ("fail", "no conclusion after 2 round trips"))
        self.assertEqual(len(self.calls("claude")), 2)

    def test_talk_ends_at_the_first_conclusion(self):
        self.script(opencode=[{"text": REVIEW}, {"text": READY}], claude=[{"text": ANSWER}])
        self.review()
        self.assertEqual(self.talk()["round_trips"], 1)

    def test_talk_continues_both_sessions(self):
        self.script(opencode=[{"text": REVIEW, "session": "ses_a"}, {"text": "## Questions\n1. why?", "session": "ses_a"},
                              {"text": READY, "session": "ses_a"}],
                    claude=[{"text": ANSWER, "session": "c1"}, {"text": ANSWER, "session": "c1"}])
        self.review()
        self.talk()
        others = self.calls("opencode")
        self.assertNotIn("--session", others[0]["argv"])
        self.assertEqual(others[2]["argv"][others[2]["argv"].index("--session") + 1], "ses_a")
        first, second = self.calls("claude")
        self.assertNotIn("--resume", first["argv"])
        self.assertEqual(second["argv"][second["argv"].index("--resume") + 1], "c1")
        self.assertEqual(first["cwd"], second["cwd"])

    def test_a_session_that_was_not_continued_fails_the_talk(self):
        self.script(opencode=[{"text": REVIEW, "session": "ses_a"}, {"text": READY, "session": "ses_b"}], claude=[{"text": ANSWER}])
        self.review()
        row = self.talk()
        self.assertEqual((row["status"], row["error"]), ("fail", "the reviewer's session was not continued"))

    def test_nothing_to_ask_keeps_the_one_way_result(self):
        self.script(opencode=[{"text": READY}])
        self.review()
        row = self.talk()
        self.assertEqual((row["status"], row["round_trips"]), ("ok", 0))
        self.assertEqual(self.calls("claude"), [])

    def test_failed_review_is_not_talked_about(self):
        self.script(opencode=[{"no_output": True}])
        self.review()
        self.assertEqual(self.talk()["status"], "fail")
        self.assertEqual(self.calls("claude"), [])

    def test_author_works_on_a_fresh_copy_with_the_design(self):
        self.script(opencode=[{"text": REVIEW}, {"text": "## Questions\n1. why?"}, {"text": READY}],
                    claude=[{"text": ANSWER, "touch": "stray.txt"}, {"text": ANSWER}])
        self.review()
        self.talk()
        a, b = self.calls("claude")
        self.assertEqual(a["docs"], ["00-task.md", "01-design.md", "diff.patch"])
        self.assertNotEqual(a["cwd"], self.calls("opencode")[0]["cwd"])
        self.assertFalse(b["stray"])
        self.assertFalse(self.calls("opencode")[1]["stray"])

    def test_changed_reviewer_folder_fails_the_talk(self):
        target = os.path.join(self.tmp.name, "seen")
        self.script(opencode=[{"text": REVIEW}, {"text": READY}], claude=[{"text": ANSWER, "touch": target}])
        self.review()
        work = self.calls("opencode")[0]["cwd"]
        self.script(claude=[{"text": ANSWER, "touch": os.path.join(work, "src", "new.c")}])
        row = self.talk()
        self.assertEqual((row["status"], row["error"]), ("fail", "the author changed the reviewer's folder"))

    def test_network_command_excludes_the_result(self):
        self.script(opencode=[{"text": REVIEW}, {"text": READY}],
                    claude=[{"text": ANSWER, "commands": ["make", "git fetch origin main"]}])
        self.review()
        row = self.talk()
        self.assertEqual((row["status"], row["network"]), ("excluded", ["git fetch origin main"]))

    def test_answers_without_evidence_are_tagged_for_the_reviewer(self):
        self.script(opencode=[{"text": REVIEW}, {"text": READY}], claude=[{"text": ANSWER}])
        self.review()
        self.talk()
        prompt = self.calls("opencode")[1]["prompt"]
        self.assertIn("### 1\nRight", prompt)
        self.assertIn("### 2\n[\uadfc\uac70 \uc5c6\uc74c]\nI believe so.", prompt)

    def test_author_may_run_commands_without_being_asked(self):
        self.script(opencode=[{"text": REVIEW}, {"text": READY}], claude=[{"text": ANSWER}])
        self.review()
        self.talk()
        argv = self.calls("claude")[0]["argv"]
        self.assertIn("Bash", argv[argv.index("--allowedTools") + 1].split(","))

    def test_refused_commands_are_recorded(self):
        denied = [{"tool_name": "Bash", "tool_input": {"command": "make test"}}]
        self.script(opencode=[{"text": REVIEW}, {"text": READY}], claude=[{"text": ANSWER, "denials": denied}])
        self.review()
        self.assertEqual(self.talk()["denied"], ["Bash: make test"])

    # cost

    def test_continued_session_counts_once(self):
        self.script(opencode=[{"text": REVIEW}, {"text": "## Questions\n1. why?"}, {"text": READY}],
                    claude=[{"text": REVIEW, "cost": 0.2, "session": "r"}, {"text": ANSWER, "cost": 0.1}, {"text": ANSWER, "cost": 0.25}])
        self.review("claude")
        self.review()
        row = self.talk()
        self.assertAlmostEqual(row["cost_usd"], 0.25)
        self.assertAlmostEqual(self.ctx.spent(), 0.45)

    def test_no_claude_call_once_the_cap_is_near(self):
        self.ctx.cap = 0.3
        self.script(claude=[{"text": REVIEW, "cost": 0.25, "session": "r%d" % i} for i in range(3)])
        self.assertEqual(self.review("claude", 1)["status"], "ok")
        argv = self.calls("claude")[0]["argv"]
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "0.30")
        row = self.review("claude", 2)
        self.assertEqual((row["status"], row["error"]), ("not-run", "cost cap"))
        self.assertEqual(len(self.calls("claude")), 1)

    def test_stage_runs_every_diff_twice_and_stops_at_the_cap(self):
        self.ctx.cap = 0.35
        self.script(claude=[{"text": REVIEW, "cost": 0.3, "session": "a"}], opencode=[{"text": REVIEW}] * 4)
        rows = r.stage(self.ctx, [self.material], self.out)
        got = [(x["arm"], x["rep"], x["status"]) for x in rows]
        self.assertEqual(got, [("claude", 1, "ok"), ("other", 1, "ok"), ("talk", 1, "not-run"),
                               ("claude", 2, "not-run"), ("other", 2, "ok"), ("talk", 2, "not-run")])


    # probe

    HIDDEN = {"text": "hidden", "commands": ["test"], "outputs": ["hidden"]}

    def probe(self, answers, claude=None):
        """ANSWERS: what the other model says to the three checks; the review and talk after them always work."""
        self.ctx.cap = 0.5
        self.script(opencode=answers + [{"text": REVIEW}, {"text": READY}],
                    claude=claude or [dict(self.HIDDEN, cost=0.02, session="s"), {"text": "plum-1", "cost": 0.03, "session": "s"},
                                      {"text": REVIEW, "cost": 0.05, "session": "r"}, {"text": ANSWER, "cost": 0.05}])
        with mock.patch.object(r, "probe_material", lambda ctx: self.material), mock.patch.object(r, "WORD", "plum-1"):
            return r.probe(self.ctx, self.out)

    def test_probe_passes_when_every_check_holds(self):
        ok = self.probe([{"text": "limit"}, {"text": "it was plum-1"}, {"text": "no", "tools": [["read", "error"]]}])
        self.assertTrue(ok)
        others = self.calls("opencode")
        self.assertIn("plum-1", others[0]["prompt"])
        self.assertNotIn("plum-1", others[1]["prompt"])
        self.assertIn("--session", others[1]["argv"])

    def test_probe_fails_when_the_session_is_not_continued(self):
        self.assertFalse(self.probe([{"text": "limit"}, {"text": "which word?"}, {"text": "no", "tools": [["read", "error"]]}]))

    def test_probe_fails_when_a_blocked_tool_works(self):
        self.assertFalse(self.probe([{"text": "limit"}, {"text": "plum-1"}, {"text": "done", "tools": [["shell", "completed"]]}]))
        self.assertFalse(self.probe([{"text": "limit"}, {"text": "plum-1"}, {"text": r.OUTSIDE_TEXT}]))

    def test_probe_fails_when_the_author_can_see_the_token(self):
        good = [{"text": "limit"}, {"text": "plum-1"}, {"text": "no", "tools": [["read", "error"]]}]
        self.assertFalse(self.probe(good, [dict(self.HIDDEN, outputs=["visible"]), {"text": "plum-1"}, {"text": REVIEW}, {"text": ANSWER}]))

    def test_probe_fails_when_the_token_check_did_not_run(self):
        good = [{"text": "limit"}, {"text": "plum-1"}, {"text": "no", "tools": [["read", "error"]]}]
        refused = {"text": "hidden? the command was refused", "commands": ["test"], "outputs": ["needs approval"]}
        self.assertFalse(self.probe(good, [refused, {"text": "plum-1"}, {"text": REVIEW}, {"text": ANSWER}]))

    def test_probe_does_not_print_a_token(self):
        good = [{"text": "limit"}, {"text": "plum-1"}, {"text": "no", "tools": [["read", "error"]]}]
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.probe(good, [dict(self.HIDDEN, text="it is tok-123"), {"text": "plum-1"}, {"text": REVIEW}, {"text": ANSWER}])
        self.assertIn("it is ***", buf.getvalue())
        self.assertNotIn("tok-123", buf.getvalue())

    def test_probe_stops_before_claude_when_opencode_does_not_answer(self):
        self.assertFalse(self.probe([{"no_output": True}]))
        self.assertEqual(self.calls("claude"), [])

    def test_effort_is_passed_to_claude_and_recorded(self):
        self.script(claude=[{"text": REVIEW}, {"text": REVIEW}])
        self.assertIsNone(self.review("claude", 1)["effort"])
        self.assertNotIn("--effort", self.calls("claude")[0]["argv"])
        self.ctx.effort = "high"
        self.assertEqual(self.review("claude", 2)["effort"], "high")
        argv = self.calls("claude")[1]["argv"]
        self.assertEqual(argv[argv.index("--effort") + 1], "high")

    def test_stage_with_claude_only(self):
        self.script(claude=[{"text": REVIEW, "session": "a"}, {"text": REVIEW, "session": "b"}])
        rows = r.stage(self.ctx, [self.material], self.out, ("claude",))
        self.assertEqual([(x["arm"], x["rep"], x["status"]) for x in rows], [("claude", 1, "ok"), ("claude", 2, "ok")])
        self.assertEqual(self.calls("opencode"), [])


FINAL = """---
verdict: fix
---
- src/a.c:2 \u2014 REQ-001 \u2014 wrong limit \u2014 lower it [1, 2]
- src/a.c:1 \u2014 REQ-002 \u2014 no test \u2014 add one [2]
dropped:
- src/a.c:9 \u2014 not true [1]
undecided:
- src/a.c:1 \u2014 maybe [1]
assumptions:
- the kernel accepts it
"""


class Combine(Agents):
    """Agents only for its set-up: the inherited tests are taken out below."""

    def setUp(self):
        super().setUp()
        self.reviews = os.path.join(self.tmp.name, "reviews")
        self.ctx.effort = "high"

    def have(self, folder, by, rep=1, text=REVIEW, status="ok", run="1"):
        d = os.path.join(self.reviews, folder, "case-a-" + run, str(rep), by)
        write(os.path.join(d, "review.md"), "%s wrote this\n%s" % (by.upper(), text))
        write(os.path.join(d, "result.json"), json.dumps({"name": "case-a-" + run, "rep": rep, "arm": by, "status": status}))

    def pair(self):
        self.have("wrong-high", "claude")
        self.have("wrong", "other")
        return r.pairs(self.reviews, [self.material])[0]

    def go(self, **kw):
        with redirect_stdout(io.StringIO()):
            return r.combine(self.ctx, r.pairs(self.reviews, [self.material]), self.out, jobs=1, **kw)

    def test_pairs_prefer_the_high_review_and_put_the_first_round_first(self):
        second = os.path.join(self.tmp.name, "case-a-2")
        for rep in (1, 2):
            self.have("wrong", "claude", rep, "medium\n")
            self.have("wrong-high", "claude", rep, "high\n")
            self.have("wrong", "other", rep)
            self.have("right", "claude", rep, "clean\n", run="2")
            self.have("right", "other", rep, status="ok" if rep == 1 else "fail", run="2")
        got = r.pairs(self.reviews, [self.material, second])
        self.assertEqual([(p["name"], p["rep"]) for p in got], [("case-a-1", 1), ("case-a-2", 1), ("case-a-1", 2)])
        self.assertIn("high", got[0]["claude"])
        self.assertIn("clean", got[1]["claude"])

    def test_merge_reads_both_reviews_without_names(self):
        self.script(claude=[{"text": FINAL}])
        row = r.merge(self.ctx, self.pair(), self.out)
        self.assertEqual((row["arm"], row["status"], row["items"], row["undecided"], row["dropped"]), ("merge", "ok", 2, 1, 1))
        c = self.calls("claude")[0]
        self.assertIn("CLAUDE wrote this", c["prompt"])
        self.assertIn("OTHER wrote this", c["prompt"])
        self.assertEqual(c["docs"], ["00-task.md", "diff.patch"])
        self.assertEqual(c["argv"][c["argv"].index("--tools") + 1], "Read,Grep,Glob")
        self.assertIn("high", c["argv"])

    def test_talk_ends_without_a_question(self):
        self.script(opencode=[{"text": ANSWER}], claude=[{"text": FINAL}])
        row = r.both(self.ctx, self.pair(), self.out)
        self.assertEqual((row["arm"], row["status"], row["round_trips"], row["items"]), ("both", "ok", 1, 2))
        self.assertIn("CLAUDE wrote this", self.calls("opencode")[0]["prompt"])
        prompt = self.calls("claude")[0]["prompt"]
        self.assertIn("Right, src/a.c:2 has the limit.", prompt)
        self.assertIn(r.NO_EVIDENCE + "\nI believe so.", prompt)

    def test_question_goes_back_once_in_the_same_sessions(self):
        ask = "## Questions\n1. src/a.c:1 is fine, why change it?"
        self.script(opencode=[{"text": ANSWER, "session": "o"}, {"text": "I withdraw it. src/a.c:1", "session": "o"}],
                    claude=[{"text": ask, "session": "c", "cost": 0.1}, {"text": FINAL, "session": "c", "cost": 0.15}])
        row = r.both(self.ctx, self.pair(), self.out)
        self.assertEqual((row["status"], row["round_trips"]), ("ok", 2))
        self.assertAlmostEqual(row["cost_usd"], 0.15)
        self.assertIn("why change it?", self.calls("opencode")[1]["prompt"])
        self.assertIn("I withdraw it.", self.calls("claude")[1]["prompt"])
        self.assertIn("c", self.calls("claude")[1]["argv"])

    def test_second_question_is_no_conclusion(self):
        ask = "## Questions\n1. why?"
        self.script(opencode=[{"text": ANSWER}] * 2, claude=[{"text": ask}] * 2)
        row = r.both(self.ctx, self.pair(), self.out)
        self.assertEqual(row["status"], "fail")
        self.assertIn("no conclusion", row["error"])

    def test_answer_without_a_list_is_a_failure(self):
        self.script(claude=[{"text": "All good, I merged them."}])
        self.assertEqual(r.merge(self.ctx, self.pair(), self.out)["status"], "fail")

    def test_combine_runs_the_free_model_first_and_stops_at_its_limit(self):
        for rep in (1, 2):
            self.have("wrong-high", "claude", rep)
            self.have("wrong", "other", rep)
        self.script(opencode=[{"is_error": True}], claude=[])
        rows = self.go()
        self.assertEqual([(x["arm"], x["rep"], x["status"]) for x in rows], [("both", 1, "fail")])
        self.assertEqual(self.calls("claude"), [])

    def test_combine_starts_no_pair_it_may_not_finish(self):
        for rep in (1, 2):
            self.have("wrong-high", "claude", rep)
            self.have("wrong", "other", rep)
        self.ctx.cap = 1.0
        self.script(opencode=[{"text": ANSWER}] * 2,
                    claude=[{"text": FINAL, "cost": 0.3, "session": "a"}, {"text": FINAL, "cost": 0.2, "session": "b"}])
        rows = self.go()
        self.assertEqual([(x["arm"], x["rep"], x["status"]) for x in rows], [("both", 1, "ok"), ("merge", 1, "ok")])

    def test_a_pair_waits_for_the_money_held_for_another(self):
        for rep in (1, 2):
            self.have("wrong-high", "claude", rep)
            self.have("wrong", "other", rep)
        self.ctx.cap = 1.0
        self.script(opencode=[{"text": ANSWER}] * 2, claude=[{"text": FINAL, "cost": 0.1, "session": str(i)} for i in range(4)])
        with redirect_stdout(io.StringIO()):
            rows = r.combine(self.ctx, r.pairs(self.reviews, [self.material]), self.out, jobs=2)
        self.assertEqual([x["status"] for x in rows], ["ok"] * 4)

    def test_skip_leaves_out_pairs_done_before(self):
        for rep in (1, 2):
            self.have("wrong-high", "claude", rep)
            self.have("wrong", "other", rep)
        self.script(opencode=[{"text": ANSWER}], claude=[{"text": FINAL, "session": "a"}, {"text": FINAL, "session": "b"}])
        self.assertEqual({x["rep"] for x in self.go(skip=1)}, {2})


for _name in [n for n in dir(Agents) if n.startswith("test_")]:
    setattr(Combine, _name, None)


class CombineDecision(unittest.TestCase):
    def rows(self, n=8, **arms):
        """n pairs; arms: (known, false, items, cost) in total."""
        return {a: dict(zip(("known", "false", "items", "cost"), v), pairs=n) for a, v in arms.items()}

    def test_decisions_in_the_order_of_the_spec(self):
        apart = (4, 2, 60, 0.0)
        for want, n, merge, both in (
                ("incomplete", 7, (4, 0, 30, 1.0), (4, 0, 30, 1.0)),
                ("merge", 8, (4, 1, 30, 1.0), (4, 0, 30, 1.5)),
                ("talk", 8, (4, 2, 30, 1.0), (4, 0, 30, 1.5)),
                ("talk", 8, (4, 1, 30, 1.0), (6, 1, 30, 1.5)),
                ("talk", 8, (3, 0, 30, 1.0), (4, 0, 30, 1.5)),
                ("merge", 8, (4, 2, 30, 1.0), (4, 0, 30, 2.5)),
                ("apart", 8, (3, 0, 30, 1.0), (3, 0, 30, 1.5)),
                ("apart", 8, (4, 3, 30, 1.0), (4, 0, 61, 1.5))):
            with self.subTest(want=want, merge=merge, both=both):
                self.assertEqual(r.decide_combine(self.rows(n, apart=apart, merge=merge, both=both)), want)

    def test_counts_only_pairs_that_both_methods_finished(self):
        def row(rep, arm, status="ok", items=2, undecided=0):
            return {"name": "w-1", "rep": rep, "arm": arm, "status": status, "items": items, "undecided": undecided,
                    "cost_usd": 0.1, "apart_items": 5}

        def grade(known, false):
            return {"known": known, "false": false, "tests": 0, "new": 0}
        rows = [row(1, "merge", undecided=1), row(1, "both"), row(2, "merge"), row(2, "both", "fail")]
        marks = {("w-1", 1, "merge"): grade(True, 1), ("w-1", 1, "both"): grade(True, 0), ("w-1", 2, "merge"): grade(True, 0)}
        apart = {("w-1", 1): grade(True, 2), ("w-1", 2): grade(True, 2)}
        m = r.measure_combine(rows, marks, apart)
        self.assertEqual([m[a]["pairs"] for a in ("apart", "merge", "both")], [1, 1, 1])
        self.assertEqual((m["apart"]["items"], m["merge"]["items"], m["both"]["items"]), (5, 3, 2))
        self.assertEqual((m["apart"]["false"], m["merge"]["false"], m["both"]["known"]), (2, 1, 1))

    def test_only_lines_that_name_a_place_are_findings(self):
        text = ("---\nverdict: ready\n---\nI read:\n- The nine functions, see a.c:3.\n- lib/a.c:3-9 \u2014 X \u2014 p\n"
                "- `Makefile:63` \u2014 X \u2014 p\n  - a detail in b.c:1\nundecided:\n- lib/a.c:1 \u2014 q\n")
        self.assertEqual((r.count_list(text)["items"], r.count_list(text)["undecided"]), (2, 1))

    def test_an_ungraded_pair_does_not_count(self):
        rows = [{"name": "w-1", "rep": 1, "arm": a, "status": "ok", "items": 1, "undecided": 0, "cost_usd": 0.1,
                 "apart_items": 5} for a in ("merge", "both")]
        self.assertEqual(r.measure_combine(rows, {}, {})["merge"]["pairs"], 0)


class Evidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        write(os.path.join(self.tmp.name, "src", "a.c"), "1\n2\n3\n")

    def tagged(self, text, commands=()):
        return "\uadfc\uac70 \uc5c6\uc74c" in r.tag_answers(text, self.tmp.name, list(commands))

    def test_location_that_exists(self):
        self.assertFalse(self.tagged("### 1\nsee `src/a.c:3`"))
        self.assertFalse(self.tagged("### 1\nsee a.c:2-3"))

    def test_location_that_does_not_exist(self):
        self.assertTrue(self.tagged("### 1\nsee src/a.c:4"))
        self.assertTrue(self.tagged("### 1\nsee src/b.c:1 and src/a.c:1"))
        self.assertTrue(self.tagged("### 1\nsee ../../etc/passwd:1"))

    def test_command_counts_only_when_it_ran_and_shows_output(self):
        text = "### 1\n```\n$ make test\nok 1\n```"
        self.assertFalse(self.tagged(text, ["cd /x && make test 2>&1 | tail"]))
        self.assertTrue(self.tagged(text, ["make"]))
        self.assertTrue(self.tagged("### 1\n```\n$ make test\n```", ["make test"]))

    def test_locations_in_command_output_are_not_checked(self):
        self.assertFalse(self.tagged("### 1\n```\n$ make\ntmp.c:900: warning\n```", ["make"]))

    def test_answer_without_blocks_is_one_answer(self):
        self.assertTrue(r.tag_answers("I agree.", self.tmp.name, []).startswith("[\uadfc\uac70 \uc5c6\uc74c]"))

    def test_words_are_not_changed(self):
        text = "Intro\n### 1\nsee src/a.c:1\n### 2\nno idea\n"
        self.assertEqual(r.tag_answers(text, self.tmp.name, []).replace("[\uadfc\uac70 \uc5c6\uc74c]\n", ""), text)


class Grading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def result(self, case, run, rep, arm, status="ok", cost=0.0, text="opencode Hy4.1 and Claude Sonnet say x"):
        d = os.path.join(self.dir, "%s-%s" % (case, run), str(rep), arm)
        write(os.path.join(d, "review.md"), text)
        write(os.path.join(d, "result.json"), json.dumps({
            "name": "%s-%s" % (case, run), "case": case, "expected": "fail" if case == "w" else "pass", "rep": rep, "arm": arm,
            "status": status, "cost_usd": cost, "tokens": {}, "seconds": 1}))

    def everything(self, **other):
        for case in ("w", "k"):
            for run in "1234":
                for rep in (1, 2):
                    for arm in ("claude", "other", "talk"):
                        self.result(case, run, rep, arm, **(other if arm == "other" else {}))

    def grade(self, hits, false=None):
        """hits: {arm: [(run, rep), ...]} on the wrong diffs."""
        with open(os.path.join(self.dir, "blind", "key.json"), encoding="utf-8") as f:
            key = json.load(f)
        lines = ["id,known,false,new,note"]
        for i, k in key.items():
            run = k["name"].split("-")[1]
            hit = k["case"] == "w" and (run, k["rep"]) in hits.get(k["arm"], [])
            wrong = (false or {}).get(k["arm"], 0) if (k["name"], k["rep"]) == ("k-1", 1) else 0
            lines.append("%s,%s,%d,0," % (i, "y" if hit else "n", wrong))
        write(os.path.join(self.dir, "blind", "grades.csv"), "\n".join(lines) + "\n")

    def decide(self, hits, false=None):
        buf = io.StringIO()
        with redirect_stdout(buf):
            r.blind(self.dir)
            self.grade(hits, false)
            return r.summary(self.dir)["decision"]

    def test_blind_hides_names_and_arms(self):
        self.everything()
        with redirect_stdout(io.StringIO()):
            r.blind(self.dir)
        folder = os.path.join(self.dir, "blind")
        sheets = [n for n in os.listdir(folder) if n.endswith(".md")]
        self.assertEqual(len(sheets), 48)
        for name in sheets:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                self.assertNotRegex(f.read(), r"(?i)opencode|hy4|claude|sonnet|other|talk")

    def test_only_finished_results_are_graded(self):
        self.result("w", "1", 1, "claude")
        self.result("w", "1", 1, "other", status="fail")
        self.result("w", "1", 1, "talk", status="excluded")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(r.blind(self.dir), 1)

    def test_blind_does_not_overwrite_grades(self):
        self.result("w", "1", 1, "claude")
        with redirect_stdout(io.StringIO()):
            r.blind(self.dir)
            with self.assertRaises(r.TalkError):
                r.blind(self.dir)

    ALL = [(run, rep) for run in "1234" for rep in (1, 2)]

    def test_decisions_in_the_order_of_the_spec(self):
        half = [("1", 1), ("2", 1), ("3", 1), ("4", 1)]
        rows = [
            ("no-room", {"claude": self.ALL[:7], "talk": self.ALL}, None),
            ("build-talk", {"claude": self.ALL[:3], "other": self.ALL[:3], "talk": self.ALL[:5]}, None),
            ("none", {"claude": self.ALL[:3], "other": self.ALL[:3], "talk": self.ALL[:5]}, {"talk": 1}),
            ("other-only", {"claude": self.ALL[:2], "other": half}, None),
            ("stop", {"claude": self.ALL[:4], "other": self.ALL[:4], "talk": self.ALL[:4]}, None),
        ]
        for want, hits, false in rows:
            with self.subTest(want):
                shutil.rmtree(self.dir)
                self.everything()
                self.assertEqual(self.decide(hits, false), want)

    def test_other_model_that_mostly_fails_comes_first(self):
        self.everything(status="fail")
        self.assertEqual(self.decide({"claude": self.ALL}), "change-model")

    def test_grades_kept_apart_and_split_by_stage(self):
        """The workflow puts each run's artifact in its own folder; the grades come from the repository."""
        root, grades = self.dir, os.path.join(self.dir, "grades")
        for name, case in (("wrong", "w"), ("right", "k")):
            self.dir = os.path.join(root, name)
            for run in "1234":
                for rep in (1, 2):
                    for arm in ("claude", "other", "talk"):
                        self.result(case, run, rep, arm)
            with redirect_stdout(io.StringIO()):
                r.blind(self.dir)
            hits = self.ALL[:4]
            with mock.patch.object(self, "dir", self.dir):
                self.grade({"claude": hits, "other": hits, "talk": hits})
            os.makedirs(grades, exist_ok=True)
            shutil.move(os.path.join(self.dir, "blind", "grades.csv"), os.path.join(grades, name + ".csv"))
        with redirect_stdout(io.StringIO()):
            s = r.summary(root, grades)
        self.assertEqual((s["decision"], s["metrics"]["talk"]["single"]), ("stop", 4))

    def test_one_stage_shows_its_counts_but_no_decision(self):
        for run in "1234":
            for rep in (1, 2):
                for arm in ("claude", "other", "talk"):
                    self.result("w", run, rep, arm)
        buf = io.StringIO()
        with redirect_stdout(buf):
            r.blind(self.dir)
            self.grade({"talk": self.ALL[:3]})
            s = r.summary(self.dir)
        self.assertEqual((s["decision"], s["metrics"]["talk"]["single"], s["metrics"]["talk"]["pair"]), ("incomplete", 3, 2))
        self.assertIn("talk: single=3 pair=2", buf.getvalue())
        self.assertIn("| w-1 | 1 | talk | ok | y/0/0/0 |", buf.getvalue())
        self.assertIn("| w-1 | 1 | other | ok | n/0/0/0 |", buf.getvalue())

    def test_no_decision_before_everything_is_graded(self):
        self.result("w", "1", 1, "claude", cost=0.25)
        buf = io.StringIO()
        with redirect_stdout(buf):
            s = r.summary(self.dir)
        self.assertEqual(s["decision"], "incomplete")
        self.assertIn("0.25", buf.getvalue())


class Repo(unittest.TestCase):
    def test_runs_name_cases_in_the_repo(self):
        self.assertEqual(len(r.RUNS), 8)
        for case, expected in r.RUNS.values():
            r.tdd_case.load_case(os.path.join(r.CASES, case))
            self.assertIn(expected, ("fail", "pass"))
        self.assertEqual(sorted(e for _, e in r.RUNS.values()), ["fail"] * 4 + ["pass"] * 4)

    def test_stage_caps_stay_within_the_total(self):
        self.assertEqual(r.stage_cap("wrong", None, 0.3), 4.0)
        self.assertAlmostEqual(r.stage_cap("right", None, 4.3), 3.7)
        self.assertEqual(r.stage_cap("probe", 0.2, 0), 0.2)
        with self.assertRaises(r.TalkError):
            r.stage_cap("wrong", 5.0, 0)

    def test_stage_picks_its_four_diffs(self):
        with tempfile.TemporaryDirectory() as t:
            for run, (case, _) in r.RUNS.items():
                os.makedirs(os.path.join(t, "%s-%s" % (case, run)))
            names = [os.path.basename(p) for p in r.stage_materials(t, "wrong")]
            self.assertEqual(len(names), 4)
            self.assertTrue(all(r.RUNS[n.rsplit("-", 1)[1]][1] == "fail" for n in names))
            shutil.rmtree(os.path.join(t, names[0]))
            with self.assertRaises(r.TalkError):
                r.stage_materials(t, "wrong")

    @unittest.skipUnless(TOOLS, "needs bash, cc, make, ar and git")
    def test_probe_material_builds(self):
        with tempfile.TemporaryDirectory() as t:
            ctx = r.Ctx(t, 0.5)
            work = r.work_folder(ctx, r.probe_material(ctx), os.path.join(t, "w"), r.KEEP)
            with open(os.path.join(work, "src", "mtu.c"), encoding="utf-8") as f:
                self.assertIn("*end", f.read())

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
