"""Tests for scripts/second_review.py: the review by another model, and what happens when it does not come.

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_second_review.py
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
from helpers import read, run_script, tddlib, write  # noqa: E402

HAVE_GIT = shutil.which("git") is not None
MODEL = "corp/some-model:v1"
REVIEW = "I looked.\n\n---\nverdict: fix\n---\n- src/a.c:1 \u2014 A-001 \u2014 wrong \u2014 fix it\n"

FAKE = """#!%s -I
import json, os, sys, time
base = os.environ["FAKE_DIR"]
if sys.argv[1:] == ["--version"]:
    print(os.environ.get("FAKE_VERSION", "2.6.7"))
    sys.exit(0)
files = sorted(os.path.relpath(os.path.join(d, n), ".") for d, _, ns in os.walk(".") for n in ns)
with open(os.path.join(base, "call.json"), "w") as f:
    json.dump({"argv": sys.argv[1:], "prompt": sys.stdin.read(), "cwd": os.getcwd(), "files": files,
               "config": json.loads(os.environ["OPENCODE_CONFIG_CONTENT"]),
               "project_config": os.environ.get("OPENCODE_DISABLE_PROJECT_CONFIG")}, f)
step = json.load(open(os.path.join(base, "step.json")))
time.sleep(step.get("sleep", 0))
def out(kind, **part):
    print(json.dumps({"type": kind, "sessionID": "s", "part": dict(part, messageID=part.pop("m", "m1"))}), flush=True)
out("step_start"); out("text", text="Let me look.")
for tool, status in step.get("tools", [["read", "completed"]]):
    out("tool_use", tool=tool, state={"status": status})
out("step_start", m="m2")
if step.get("text"):
    out("text", m="m2", text=step["text"])
if step.get("error"):
    print(json.dumps({"type": "error", "sessionID": "s", "error": {"message": step["error"]}}))
sys.exit(step.get("rc", 0))
""" % sys.executable


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(args),
                   cwd=root, check=True, capture_output=True)


@unittest.skipUnless(HAVE_GIT, "needs git")
class SecondReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "project")
        self.fake = os.path.join(self.tmp.name, "fake")
        write(self.fake, "opencode", FAKE)
        os.chmod(os.path.join(self.fake, "opencode"), 0o755)
        self.env = {"PATH": self.fake + os.pathsep + os.environ["PATH"], "FAKE_DIR": self.fake,
                    "TMPDIR": os.path.join(self.tmp.name, "t")}
        os.makedirs(self.env["TMPDIR"])
        write(self.root, "src/a.c", "int a;\n")
        write(self.root, "specs/a.md", "- A-001: x\n")
        write(self.root, ".gitignore", "secret.env\n")
        write(self.root, "secret.env", "PASSWORD=1\n")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.answer(text=REVIEW)

    def answer(self, **step):
        write(self.fake, "step.json", json.dumps(step))

    def script(self, name, *args, **env):
        r = run_script(name, args, root=self.root, env=dict(self.env, **env))
        return r.returncode, (json.loads(r.stdout) if r.stdout.startswith("{") else r.stdout + r.stderr)

    def begin(self, *args, **env):
        rc, out = self.script("state.py", "start", "--goal", "fix a", "--mode", "reviewed", "--second-reviewer", MODEL,
                              *args, **env)
        self.assertEqual(rc, 0, out)
        self.run_dir = os.path.join(self.root, out["run_dir"])
        write(self.root, "src/a.c", "int b;\n")
        write(self.root, "tests/test_a.c", "/* spec: A-001 */\n")
        write(self.run_dir, "01-design.md", "the author's reasoning\n")
        self.assertEqual(self.script("state.py", "diff")[0], 0)
        self.assertEqual(self.script("state.py", "phase", "review")[0], 0)
        return out

    def claude_review(self, text=REVIEW):
        r = run_script("subagent_stop.py", root=self.root, env=self.env,
                       stdin={"agent_type": "tdd-pipeline:final-reviewer", "last_assistant_message": text})
        self.assertEqual(r.returncode, 0, r.stderr)

    def call(self):
        return json.loads(read(self.fake, "call.json"))

    # choosing it

    def test_off_unless_a_model_is_named(self):
        rc, out = self.script("state.py", "start", "--goal", "x", "--mode", "reviewed")
        self.assertEqual(rc, 0)
        self.assertNotIn("second_reviewer", out)
        self.assertNotEqual(self.script("second_review.py", "start")[0], 0)

    def test_model_from_the_project_file_and_none_for_one_run(self):
        write(self.root, ".tdd/second-reviewer", MODEL + "\n")
        self.assertEqual(self.script("state.py", "start", "--goal", "x", "--mode", "reviewed")[1]["second_reviewer"], MODEL)
        out = self.script("state.py", "start", "--goal", "x", "--mode", "reviewed", "--second-reviewer", "none")[1]
        self.assertNotIn("second_reviewer", out)
        self.assertNotIn("second_reviewer", self.script("state.py", "start", "--goal", "x", "--mode", "single")[1])

    def test_start_refuses_what_cannot_work(self):
        for args, env, why in ((["--mode", "single", "--second-reviewer", MODEL], {}, "reviewed"),
                               (["--mode", "reviewed", "--second-reviewer", "--auto"], {}, None),
                               (["--mode", "reviewed", "--second-reviewer=-x/y"], {}, "provider/model"),
                               (["--mode", "reviewed", "--second-reviewer", "just-a-name"], {}, "provider/model"),
                               (["--mode", "reviewed", "--second-reviewer", MODEL], {"FAKE_VERSION": "1.9.0"}, "opencode 2"),
                               (["--mode", "reviewed", "--second-reviewer", MODEL], {"PATH": "/usr/bin:/bin"}, "PATH")):
            with self.subTest(args=args, env=env):
                rc, out = self.script("state.py", "start", "--goal", "x", *args, **env)
                self.assertNotEqual(rc, 0)
                if why:
                    self.assertIn(why, out["error"])

    # the review

    def test_reviewer_gets_a_copy_without_the_authors_notes_or_ignored_files(self):
        self.begin()
        self.assertEqual(self.script("second_review.py", "start")[0], 0)
        self.claude_review()
        self.assertEqual(self.script("second_review.py", "wait")[1]["status"], "ok")
        call = self.call()
        run = os.path.relpath(self.run_dir, self.root)
        self.assertEqual(call["files"], sorted([".gitignore", run + "/00-task.md", run + "/diff.patch", "specs/a.md",
                                                "src/a.c", "tests/test_a.c"]))
        self.assertFalse(call["cwd"].startswith(self.root))
        self.assertFalse(os.path.exists(call["cwd"]))
        self.assertIn(run, call["prompt"])
        self.assertIn("verdict: ready", call["prompt"])
        self.assertNotIn("final-reviewer", call["prompt"])
        self.assertEqual(call["argv"][call["argv"].index("--model") + 1], MODEL)

    def test_reviewer_may_only_read(self):
        self.begin()
        self.script("second_review.py", "start")
        self.claude_review()
        self.script("second_review.py", "wait")
        config = self.call()["config"]
        rules = config["agents"]["reviewer"]["permissions"]
        self.assertEqual(rules[0], {"action": "*", "resource": "*", "effect": "deny"})
        self.assertEqual({r["action"] for r in rules if r["effect"] == "allow"}, {"read", "grep", "glob"})
        self.assertEqual(rules[-1], {"action": "external_directory", "resource": "*", "effect": "deny"})
        self.assertEqual((config["share"], self.call()["project_config"]), ("disabled", "1"))

    def test_both_reviews_are_kept_and_the_merged_one_counts(self):
        self.begin()
        self.script("second_review.py", "start")
        self.claude_review("---\nverdict: ready\n---\n")
        self.assertEqual(self.script("second_review.py", "wait")[1]["status"], "ok")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run_dir, "06-review-1.md"))["verdict"], "ready")
        self.assertEqual(tddlib.read_doc(os.path.join(self.run_dir, "06-review-2.md"))["verdict"], "fix")
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "06-code-review.md")))
        run_script("subagent_stop.py", root=self.root, env=self.env,
                   stdin={"agent_type": "tdd-pipeline:review-merger", "last_assistant_message": REVIEW})
        docs = self.script("state.py", "status")[1]["docs"]
        self.assertEqual((docs["06-code-review.md"]["verdict"], docs["06-review-2.md"]["verdict"]), ("fix", "fix"))
        self.assertIn("review=fix mode=reviewed second_review=ok", self.script("state.py", "finish")[1])

    def test_no_fixing_before_the_two_reviews_are_one_list(self):
        self.begin()
        self.script("second_review.py", "start")
        self.claude_review()
        self.assertEqual(self.script("second_review.py", "wait")[1]["status"], "ok")
        for name in ("tests", "red", "implement", "fix"):
            with self.subTest(phase=name):
                rc, out = self.script("state.py", "phase", name)
                self.assertNotEqual(rc, 0)
                self.assertIn("06-code-review.md", out["error"])
                self.assertEqual(self.script("state.py", "status")[1]["phase"], "review")
        self.assertEqual(self.script("state.py", "phase", "review")[0], 0)
        run_script("subagent_stop.py", root=self.root, env=self.env,
                   stdin={"agent_type": "tdd-pipeline:review-merger", "last_assistant_message": REVIEW})
        self.assertEqual(self.script("state.py", "phase", "tests")[0], 0)

    def test_wait_says_running_and_can_be_asked_again(self):
        self.answer(text=REVIEW, sleep=2)
        self.begin()
        self.script("second_review.py", "start")
        self.claude_review()
        self.assertEqual(self.script("second_review.py", "wait", "--for", "0")[1]["status"], "running")
        self.assertEqual(self.script("second_review.py", "wait")[1]["status"], "ok")

    # when it does not come

    def failed(self, why, **env):
        self.begin()
        self.script("second_review.py", "start", **env)
        self.claude_review()
        rc, out = self.script("second_review.py", "wait", **env)
        self.assertEqual((rc, out["status"]), (0, "failed"), out)
        self.assertIn(why, out["error"])
        doc = tddlib.read_doc(os.path.join(self.run_dir, "06-code-review.md"))
        self.assertEqual(doc["verdict"], "fix")
        self.assertIn(why, doc["second_review"])
        self.assertIn("src/a.c:1", read(self.run_dir, "06-code-review.md"))
        self.assertIn("second_review=failed", self.script("state.py", "finish")[1])

    def test_error_leaves_claudes_review_and_says_so(self):
        self.answer(error="usage limit reached", rc=1)
        self.failed("usage limit reached")

    def test_slow_model_is_stopped(self):
        self.answer(text=REVIEW, sleep=30)
        self.failed("1 s", TDD_SECOND_REVIEW_TIMEOUT="1")

    def test_answer_without_a_verdict_is_not_a_clean_review(self):
        self.answer(text="Looks good to me!")
        self.failed("no verdict")

    def test_a_blocked_tool_that_ran_spoils_the_review(self):
        self.answer(text=REVIEW, tools=[["shell", "completed"]])
        self.failed("shell")

    def test_a_worker_that_died_is_a_failure(self):
        self.answer(text=REVIEW, sleep=30)
        self.begin()
        self.script("second_review.py", "start")
        self.claude_review()
        while not json.loads(read(self.run_dir, "second-review.json"))["pid"]:
            time.sleep(0.05)
        state = json.loads(read(self.run_dir, "second-review.json"))
        os.killpg(state["pid"], 9)
        self.assertEqual(self.script("second_review.py", "wait")[1]["status"], "failed")

    def test_alone_after_a_merge_without_a_list(self):
        self.begin()
        self.script("second_review.py", "start")
        self.claude_review()
        self.script("second_review.py", "wait")
        write(self.run_dir, "06-code-review.md", "---\nverdict: unknown\n---\nhm\n")
        self.assertEqual(self.script("second_review.py", "alone", "--reason", "the merge gave no list")[0], 0)
        doc = tddlib.read_doc(os.path.join(self.run_dir, "06-code-review.md"))
        self.assertEqual((doc["verdict"], doc["second_review"]), ("fix", "failed: the merge gave no list"))

    def test_no_fallback_without_claudes_review(self):
        self.answer(error="down", rc=1)
        self.begin()
        self.script("second_review.py", "start")
        rc, out = self.script("second_review.py", "wait")
        self.assertNotEqual(rc, 0)
        self.assertIn("06-review-1.md", out["error"])
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "06-code-review.md")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
