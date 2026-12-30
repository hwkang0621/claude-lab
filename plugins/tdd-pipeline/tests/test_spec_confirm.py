"""Tests for the spec confirmation step: spec_confirm.py, the spec_answer.py hook, and what state.py and
guard_tests.py refuse while a spec change is not confirmed.

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_spec_confirm.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import SCRIPTS, read, run_script, tddlib, write  # noqa: E402

SPEC = "# MTU\n\nWhy this exists.\n\n- MTU-001: a number is parsed\n- MTU-002: 0 is refused\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "specs/mtu.md", SPEC)

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, *args):
        r = run_script("state.py", ["start", "--goal", "x"] + list(args), root=self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def state(self, *args):
        return run_script("state.py", list(args), root=self.root)

    def show(self):
        r = run_script("spec_confirm.py", ["show"], root=self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def spec(self, text):
        write(self.root, "specs/mtu.md", text)

    def add_criterion(self):
        self.spec(SPEC + "- MTU-003: 1500abc is refused\n")

    def answer(self, label, code=None, question=None, **response):
        """What Claude Code 2.1.358 sends to a PostToolUse hook after AskUserQuestion."""
        q = question or "이 spec이 맞나요? (spec %s)" % (code or self.show()["code"])
        options = [{"label": l, "description": "d"} for l in ("Confirm", "Change", "Stop")]
        questions = [{"question": q, "header": "Spec", "options": options, "multiSelect": False}]
        answers = {} if label is None else {q: label}
        r = run_script("spec_answer.py", root=self.root, stdin={
            "hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "cwd": self.root,
            "tool_input": {"questions": questions, "answers": answers},
            "tool_response": dict({"questions": questions, "answers": answers, "annotations": {}}, **response)})
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def guard(self, tool, tool_input, agent=None):
        data = {"tool_name": tool, "tool_input": tool_input, "cwd": self.root}
        if agent:
            data["agent_type"] = "tdd-pipeline:" + agent
        return run_script("guard_tests.py", root=self.root, stdin=data)


class OptionTest(Base):
    def test_off_by_default(self):
        out = self.start()
        self.assertNotIn("confirm_spec", out)
        self.add_criterion()
        self.assertEqual(self.show(), {"confirm": "off"})
        self.assertEqual(self.state("phase", "tests").returncode, 0)
        self.assertNotIn("spec_confirm", self.state("finish").stdout)

    def test_on_by_file_and_off_for_one_run(self):
        write(self.root, ".tdd/confirm-spec", "on\n")
        for mode in ("single", "reviewed", "locked", "lean"):
            self.assertIs(self.start("--mode", mode)["confirm_spec"], True, mode)
        self.assertNotIn("confirm_spec", self.start("--confirm-spec", "off"))

    def test_on_by_argument(self):
        self.assertIs(self.start("--confirm-spec", "on")["confirm_spec"], True)

    def test_a_word_it_does_not_know_is_refused_not_read_as_off(self):
        write(self.root, ".tdd/confirm-spec", "ja\n")
        r = self.state("start", "--goal", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("confirm-spec", json.loads(r.stdout)["error"])

    def test_not_in_subagent_mode(self):
        self.assertEqual(self.state("start", "--goal", "x", "--mode", "subagent", "--confirm-spec", "on").returncode, 2)
        write(self.root, ".tdd/confirm-spec", "on\n")
        self.assertNotIn("confirm_spec", self.start("--mode", "subagent"))


class ShowTest(Base):
    def setUp(self):
        super().setUp()
        self.start("--confirm-spec", "on")

    def test_nothing_to_confirm_when_the_spec_did_not_change(self):
        self.assertEqual(self.show(), {"confirm": "not needed"})
        self.assertEqual(self.state("phase", "tests").returncode, 0)

    def test_spaces_and_order_are_no_change(self):
        self.spec("# MTU\nWhy  this exists.\n\n\n-   MTU-002: 0 is refused\n- MTU-001: a number   is parsed \n")
        self.assertEqual(self.show(), {"confirm": "not needed"})

    def test_shows_added_changed_and_removed_criteria(self):
        self.spec("# MTU\n\nWhy this exists.\n\n- MTU-001: a decimal number is parsed\n"
                  "- MTU-002 (removed): 0 is refused\n- MTU-003: 1500abc is refused\n")
        out = self.show()
        self.assertEqual(out["confirm"], "needed")
        self.assertEqual(out["changes"].splitlines(), [
            "changed MTU-001: a decimal number is parsed",
            "    was: a number is parsed",
            "removed MTU-002: 0 is refused",
            "added   MTU-003: 1500abc is refused"])

    def test_shows_a_deleted_line_and_a_reused_number(self):
        self.spec("- MTU-001 (removed): a number is parsed\n")
        self.answer("Confirm")
        self.spec("- MTU-001: something else\n")
        self.assertEqual(self.show()["changes"], "added   MTU-001: something else (this number was removed before)")
        self.answer("Confirm")
        self.spec("")
        self.assertEqual(self.show()["changes"], "removed MTU-001: something else (its line was deleted)")

    def test_shows_lines_that_are_not_criteria(self):
        # A criterion that goes on in a second line, and a second line with the same ID.
        self.spec(SPEC + "  unless a flag is set\n- MTU-001: a hex number is parsed\n")
        self.assertEqual(self.show()["changes"].splitlines(), [
            "other lines in mtu.md:", "    + unless a flag is set", "    + - MTU-001: a hex number is parsed"])

    def test_new_spec_file(self):
        write(self.root, "specs/net/route.md", "- NET-001: a route is added\n")
        self.assertEqual(self.show()["changes"], "added   NET-001: a route is added")

    def test_code_follows_the_change(self):
        self.add_criterion()
        first = self.show()["code"]
        self.assertEqual(self.show()["code"], first)
        self.spec(SPEC + "- MTU-003: 1500abc is accepted\n")
        self.assertNotEqual(self.show()["code"], first)


class AnswerTest(Base):
    def setUp(self):
        super().setUp()
        self.run_dir = os.path.join(self.root, self.start("--confirm-spec", "on")["run_dir"])
        self.add_criterion()

    def waits(self):
        return self.show()["confirm"] == "needed"

    def test_confirm(self):
        self.answer("Confirm")
        self.assertFalse(self.waits())
        self.assertEqual(self.state("phase", "tests").returncode, 0)

    def test_labels_that_confirm(self):
        for label in ("확인", "Confirm (Recommended)", "확인 (추천)", "confirm"):
            self.spec(SPEC + "- MTU-003: %s\n" % label)
            self.assertTrue(self.waits())
            self.answer(label)
            self.assertFalse(self.waits(), label)

    def test_everything_else_does_not_confirm(self):
        for label in ("Change", "Stop", "Confirm but drop MTU-003", "Confirm (without MTU-003)", "Confirm, Change",
                      "yes", "[No preference]", "", None):
            self.answer(label)
            self.assertTrue(self.waits(), label)

    def test_a_question_that_timed_out_does_not_confirm(self):
        self.answer("Confirm", afkTimeoutMs=60000)
        self.assertTrue(self.waits())

    def test_another_question_does_not_confirm(self):
        self.answer("Confirm", question="Use make test?")
        self.assertTrue(self.waits())

    def test_an_answer_to_an_older_text_does_not_confirm(self):
        code = self.show()["code"]
        self.spec(SPEC + "- MTU-003: 1500abc is accepted\n")
        self.answer("Confirm", code=code)
        self.assertTrue(self.waits())

    def test_a_change_after_the_confirmation_waits_again_and_shows_only_that(self):
        self.answer("Confirm")
        self.assertEqual(self.state("phase", "tests").returncode, 0)
        self.spec(SPEC + "- MTU-003: 1500abc is refused\n- MTU-004: -1 is refused\n")
        self.assertEqual(self.show()["changes"], "added   MTU-004: -1 is refused")
        self.assertEqual(self.state("phase", "red").returncode, 2)

    def test_malformed_input_is_ignored(self):
        for stdin in ("", "[]", "{}", {"tool_response": "x"}, {"tool_response": {"answers": ["Confirm"]}}):
            r = run_script("spec_answer.py", root=self.root, stdin=stdin)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertTrue(self.waits())


class RefuseTest(Base):
    def setUp(self):
        super().setUp()
        self.run_dir = os.path.join(self.root, self.start("--confirm-spec", "on")["run_dir"])
        self.add_criterion()

    def test_phases(self):
        for name in ("tests", "red", "implement", "green", "review", "fix", "done"):
            r = self.state("phase", name)
            self.assertEqual(r.returncode, 2, name)
            self.assertIn("spec_confirm.py show", json.loads(r.stdout)["error"])
        self.assertEqual(tddlib.read_phase(self.run_dir), "design")
        self.assertEqual(self.state("phase", "design-review").returncode, 0)

    def test_finish(self):
        self.assertEqual(self.state("finish").returncode, 2)
        self.assertEqual(tddlib.read_phase(self.run_dir), "design")
        out = self.state("finish", "--blocked", "nobody to ask")
        self.assertEqual(out.returncode, 0)
        self.assertTrue(out.stdout.strip().endswith("mode=single spec_confirm=waiting"), out.stdout)

    def test_report_line(self):
        self.answer("Confirm")
        self.assertIn("spec_confirm=confirmed", self.state("finish").stdout)
        self.start("--confirm-spec", "on")
        self.assertIn("spec_confirm=unchanged", self.state("finish").stdout)

    def test_status(self):
        self.assertEqual(json.loads(self.state("status").stdout)["spec_confirm"], "waiting")

    def test_test_files_cannot_be_written(self):
        for agent in (None, "test-writer"):
            r = self.guard("Write", {"file_path": os.path.join(self.root, "tests/test_mtu.c")}, agent)
            self.assertEqual(r.returncode, 2, agent)
            self.assertIn("confirmed", r.stderr)
        self.assertEqual(self.guard("Bash", {"command": "echo x > tests/test_mtu.c"}).returncode, 2)
        self.assertEqual(self.guard("Edit", {"file_path": os.path.join(self.root, "specs/mtu.md")}).returncode, 0)
        self.answer("Confirm")
        self.assertEqual(
            self.guard("Write", {"file_path": os.path.join(self.root, "tests/test_mtu.c")}).returncode, 0)

    def test_the_record_is_the_hooks_alone(self):
        agreed = os.path.join(self.run_dir, "spec-agreed", "mtu.md")
        rel = os.path.relpath(agreed, self.root)
        self.assertEqual(self.guard("Write", {"file_path": agreed}).returncode, 2)
        self.assertEqual(self.guard("Bash", {"command": "cp specs/mtu.md " + rel}).returncode, 2)
        self.assertEqual(self.guard("Bash", {"command": "echo '{}' | python3 -I '%s/spec_answer.py'" % SCRIPTS})
                         .returncode, 2)
        # Taking the old text back is fine.
        self.assertEqual(self.guard("Bash", {"command": "cp %s specs/mtu.md" % rel}).returncode, 0)


class NextRunTest(Base):
    """A run that ended without an answer leaves its text in specs/; the next run must not take it as agreed."""

    def test_the_next_run_asks_about_what_was_left_open(self):
        first = self.start("--confirm-spec", "on")["run_id"]
        self.add_criterion()
        self.state("finish", "--blocked", "nobody to ask")
        out = self.start("--confirm-spec", "on")
        self.assertEqual(out["spec_waiting_from"], first)
        self.assertEqual(self.show()["changes"], "added   MTU-003: 1500abc is refused")
        self.answer("Confirm")
        self.assertNotIn("spec_waiting_from", self.start("--confirm-spec", "on"))

    def test_not_after_the_text_was_put_back(self):
        self.start("--confirm-spec", "on")
        self.add_criterion()
        self.state("finish", "--blocked", "the user stopped")
        self.spec(SPEC)
        self.assertNotIn("spec_waiting_from", self.start("--confirm-spec", "on"))

    def test_a_run_that_was_just_abandoned_counts_too(self):
        first = self.start("--confirm-spec", "on")["run_id"]
        self.add_criterion()
        self.assertEqual(self.start("--confirm-spec", "on")["spec_waiting_from"], first)

    def test_not_for_what_the_user_wrote_after_a_run_that_was_settled(self):
        for end in (["finish"], ["finish", "--blocked", "tests still fail"]):
            self.spec(SPEC)
            self.start("--confirm-spec", "on")
            self.add_criterion()
            self.answer("Confirm")
            self.state(*end)
            self.spec(SPEC + "- MTU-009: written by hand\n")
            self.assertNotIn("spec_waiting_from", self.start("--confirm-spec", "on"), end)
            self.state("finish", "--blocked", "x")

    def test_not_after_a_run_without_the_option(self):
        self.start()
        self.add_criterion()
        self.state("finish")
        self.assertNotIn("spec_waiting_from", self.start("--confirm-spec", "on"))
        self.assertEqual(self.show(), {"confirm": "not needed"})


class HookFileTest(Base):
    def test_the_answer_hook_is_registered_and_runs_through_py_sh(self):
        hooks = json.loads(read(os.path.join(SCRIPTS, "..", "hooks", "hooks.json")))["hooks"]
        entry = [h for h in hooks.get("PostToolUse", []) if h["matcher"] == "AskUserQuestion"]
        self.assertEqual(len(entry), 1)
        self.assertIn('py.sh" spec_answer.py', entry[0]["hooks"][0]["command"])
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        r = subprocess.run(["bash", os.path.join(SCRIPTS, "py.sh"), "spec_answer.py"], input="{}", text=True,
                           capture_output=True, env=env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
