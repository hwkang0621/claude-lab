"""Tests for scripts/subagent_stop.py, the SubagentStop hook.

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_subagent_stop.py
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import make_run, read, run_script, tddlib, write  # noqa: E402


def stop(agent, message=None, active=False, transcript=None):
    data = {"hook_event_name": "SubagentStop", "agent_type": agent, "agent_id": "a1", "stop_hook_active": active}
    if message is not None:
        data["last_assistant_message"] = message
    if transcript:
        data["agent_transcript_path"] = transcript
    return data


class SubagentStopTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.run = make_run(self.root, phase="implement")
        tddlib.write_doc(os.path.join(self.run, "01-design.md"), {"status": "ready", "test_command": "true"})
        tddlib.write_doc(os.path.join(self.run, "03-tests.md"), {"new_test_command": "test -f fixed"})

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, data):
        return run_script("subagent_stop.py", root=self.root, stdin=data)

    def test_design_review_is_saved(self):
        r = self.hook(stop("tdd-pipeline:design-reviewer", "Here is the review.\n---\nverdict: approve\nissues: []\n---\nFine."))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "02-design-review.md"))["verdict"], "approve")
        self.assertTrue(read(self.run, "02-design-review.md").startswith("---\nverdict: approve"))

    def test_first_check_in_red_phase_records_red(self):
        tddlib.write_phase(self.run, "red")
        self.hook(stop("tdd-pipeline:test-checker", "---\nstatus: fail\nfailed: [t1]\n---\nt1 failed"))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "03-tests.md"))["red"], "yes")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "05-test-check-red.md"))["status"], "fail")
        # Later checks in the implement phase overwrite 05-test-check.md but not the red record.
        tddlib.write_phase(self.run, "implement")
        self.hook(stop("tdd-pipeline:test-checker", "---\nstatus: pass\n---\n"))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "03-tests.md"))["red"], "yes")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "05-test-check-red.md"))["status"], "fail")

    def test_passing_red_check_records_red_no(self):
        tddlib.write_phase(self.run, "red")
        self.hook(stop("tdd-pipeline:test-checker", "---\nstatus: pass\n---\n"))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "03-tests.md"))["red"], "no")

    def test_red_check_without_front_matter_records_unknown(self):
        tddlib.write_phase(self.run, "red")
        self.hook(stop("tdd-pipeline:test-checker", "I ran the tests."))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "03-tests.md"))["red"], "unknown")

    def test_code_review_and_test_check_are_saved(self):
        self.hook(stop("tdd-pipeline:code-reviewer", "---\nverdict: fix\n---\n- src/a.c:3 — off by one — use <="))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "06-code-review.md"))["verdict"], "fix")
        self.hook(stop("tdd-pipeline:test-checker", "---\nstatus: pass\n---\n"))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "05-test-check.md"))["status"], "pass")

    def test_final_review_is_saved_as_the_code_review(self):
        tddlib.write_phase(self.run, "review")
        r = self.hook(stop("tdd-pipeline:final-reviewer", "---\nverdict: fix\n---\n- src/a.c:3 — A-001 — x — y"))
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "06-code-review.md"))["verdict"], "fix")

    def test_review_in_a_fence_after_a_rule(self):
        msg = "Checked.\n\n---\n\nDetails.\n\n```\n---\nverdict: rework\n---\n- src/a.c:1 — x — y\n```\n"
        self.hook(stop("tdd-pipeline:code-reviewer", msg))
        doc = read(self.run, "06-code-review.md")
        self.assertEqual(tddlib.parse_front_matter(doc)[0]["verdict"], "rework")
        self.assertNotIn("```", doc)

    def test_review_without_front_matter_gets_unknown_verdict(self):
        self.hook(stop("tdd-pipeline:code-reviewer", "Looks fine to me."))
        doc = tddlib.read_doc(os.path.join(self.run, "06-code-review.md"))
        self.assertEqual(doc["verdict"], "unknown")

    def test_message_from_transcript(self):
        lines = [{"type": "user", "message": {"role": "user", "content": "go"}},
                 {"type": "assistant", "message": {"role": "assistant",
                                                   "content": [{"type": "text", "text": "---\nverdict: approve\n---\n"}]}}]
        path = write(self.root, "t.jsonl", "\n".join(json.dumps(l) for l in lines) + "\n")
        self.hook(stop("tdd-pipeline:design-reviewer", transcript=path))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "02-design-review.md"))["verdict"], "approve")

    def test_failing_implementer_is_kept_going_up_to_the_limit(self):
        for round_no in (1, 2):
            r = self.hook(stop("tdd-pipeline:implementer", active=round_no > 1))
            out = json.loads(r.stdout)
            self.assertEqual(out["decision"], "block")
            self.assertIn("05-test-result.md", out["reason"])
            self.assertIn("not the tests", out["reason"])
        r = self.hook(stop("tdd-pipeline:implementer", active=True))
        self.assertEqual(r.stdout.strip(), "")  # third failing round: let it stop
        res = tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))
        self.assertEqual((res["status"], res["round"]), ("fail", 3))

    def test_passing_implementer_stops(self):
        write(self.root, "fixed", "")
        r = self.hook(stop("tdd-pipeline:implementer"))
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))["status"], "pass")

    def test_fix_phase_records_but_never_blocks(self):
        tddlib.write_phase(self.run, "fix")
        r = self.hook(stop("tdd-pipeline:implementer"))
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))["status"], "fail")

    def test_implementer_writing_tests_in_subagent_mode_runs_nothing(self):
        tddlib.write_doc(os.path.join(self.run, "00-task.md"), {"mode": "subagent"})
        r = self.hook(stop("tdd-pipeline:implementer"))
        self.assertEqual(r.stdout.strip(), "")
        self.assertFalse(os.path.exists(os.path.join(self.run, "05-test-result.md")))

    def test_implementer_in_tests_phase_is_not_checked(self):
        tddlib.write_phase(self.run, "tests")
        r = self.hook(stop("tdd-pipeline:implementer"))
        self.assertEqual(r.stdout.strip(), "")
        self.assertFalse(os.path.exists(os.path.join(self.run, "05-test-result.md")))

    def test_no_run_or_other_agent(self):
        tddlib.write_phase(self.run, "done")
        self.assertEqual(self.hook(stop("tdd-pipeline:implementer")).stdout.strip(), "")
        tddlib.write_phase(self.run, "implement")
        self.assertEqual(self.hook(stop("Explore", "x")).stdout.strip(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
