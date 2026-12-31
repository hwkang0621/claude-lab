"""Tests for scripts/guard_tests.py, the PreToolUse hook that locks test files during implementation.

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_guard_tests.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import make_run, run_script, tddlib, write  # noqa: E402

IMPL = "tdd-pipeline:implementer"


def write_call(path, agent=None):
    data = {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": path, "content": "x"}}
    if agent:
        data["agent_type"] = agent
        data["agent_id"] = "a1"
    return data


def bash_call(cmd, agent=None):
    data = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}}
    if agent:
        data["agent_type"] = agent
    return data


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "tests/test_a.c", "/* spec: A-001 */\n")
        write(self.root, "src/a.c", "int a;\n")

    def tearDown(self):
        self.tmp.cleanup()

    def guard(self, data):
        return run_script("guard_tests.py", root=self.root, stdin=data)

    def test_no_run_allows_everything(self):
        r = self.guard(write_call("tests/test_a.c", IMPL))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_implementer_cannot_write_tests(self):
        run = make_run(self.root, phase="implement")
        r = self.guard(write_call(os.path.join(self.root, "tests", "test_a.c"), IMPL))
        self.assertEqual(r.returncode, 2)
        self.assertIn("locked", r.stderr)
        self.assertEqual(tddlib.load_counters(run).get("blocked_test_edits"), 1)
        self.assertEqual(self.guard(write_call("src/a.c", IMPL)).returncode, 0)

    def test_declared_test_file_outside_patterns_is_locked(self):
        run = make_run(self.root, phase="implement")
        tddlib.write_doc(os.path.join(run, "03-tests.md"), {"test_files": ["check/mtu_check.c"]})
        self.assertEqual(self.guard(write_call("check/mtu_check.c", IMPL)).returncode, 2)

    def test_handoff_files_belong_to_their_writer(self):
        make_run(self.root, phase="implement")
        self.assertEqual(self.guard(write_call(".tdd/r1/04-impl.md", IMPL)).returncode, 0)
        self.assertEqual(self.guard(write_call(".tdd/r1/03-tests.md", IMPL)).returncode, 2)
        self.assertEqual(self.guard(write_call(".tdd/r1/tests.sha256", IMPL)).returncode, 2)
        self.assertEqual(self.guard(write_call(".tdd/r1/03-tests.md", "tdd-pipeline:test-writer")).returncode, 0)

    def test_test_writer_may_write_tests(self):
        make_run(self.root, phase="tests")
        self.assertEqual(self.guard(write_call("tests/test_b.c", "tdd-pipeline:test-writer")).returncode, 0)

    def test_designer_writes_only_specs_and_design(self):
        make_run(self.root, phase="design")
        d = "tdd-pipeline:designer"
        self.assertEqual(self.guard(write_call("specs/mtu.md", d)).returncode, 0)
        self.assertEqual(self.guard(write_call(".tdd/r1/01-design.md", d)).returncode, 0)
        self.assertEqual(self.guard(write_call("src/a.c", d)).returncode, 2)
        self.assertEqual(self.guard(write_call("tests/test_a.c", d)).returncode, 2)

    def test_single_mode_uses_phase(self):
        run = make_run(self.root, mode="single", phase="tests")
        self.assertEqual(self.guard(write_call("tests/test_a.c")).returncode, 0)
        tddlib.write_phase(run, "implement")
        self.assertEqual(self.guard(write_call("tests/test_a.c")).returncode, 2)
        self.assertEqual(self.guard(write_call("src/a.c")).returncode, 0)

    def test_reviewed_mode_locks_like_single_and_reopens_after_the_review(self):
        run = make_run(self.root, mode="reviewed", phase="implement")
        self.assertEqual(self.guard(write_call("tests/test_a.c")).returncode, 2)
        tddlib.write_phase(run, "tests")  # the final review asked for a test
        self.assertEqual(self.guard(write_call("tests/test_a.c")).returncode, 0)
        tddlib.write_phase(run, "fix")
        self.assertEqual(self.guard(write_call("tests/test_a.c")).returncode, 2)
        self.assertEqual(self.guard(write_call("src/a.c")).returncode, 0)

    def test_subagent_mode_has_no_guard(self):
        make_run(self.root, mode="subagent", phase="implement")
        self.assertEqual(self.guard(write_call("tests/test_a.c", IMPL)).returncode, 0)

    def test_done_run_allows_everything(self):
        make_run(self.root, phase="done")
        self.assertEqual(self.guard(write_call("tests/test_a.c", IMPL)).returncode, 0)

    def test_other_plugins_agents_are_not_touched(self):
        make_run(self.root, phase="implement")
        self.assertEqual(self.guard(write_call("tests/test_a.c", "other:implementer")).returncode, 0)

    def test_bash_writes_to_tests_are_blocked(self):
        make_run(self.root, phase="implement")
        for cmd in ("sed -i 's/1/2/' tests/test_a.c",
                    "echo 'int x;' > tests/test_a.c",
                    "printf x >>tests/test_a.c",
                    "cat src/a.c | tee tests/test_a.c",
                    "rm -f tests/test_a.c",
                    "cp src/a.c tests/test_a.c",
                    "git checkout -- tests/test_a.c",
                    "cd src && echo x > ../tests/test_a.c"):
            self.assertEqual(self.guard(bash_call(cmd, IMPL)).returncode, 2, cmd)

    def test_operators_written_without_spaces(self):
        make_run(self.root, phase="implement")
        for cmd in ("make;>tests/test_a.c", "make&&>tests/test_a.c", "make||>tests/test_a.c", "make;>>tests/test_a.c",
                    "make;&>tests/test_a.c", "(make)>tests/test_a.c", "(make);rm tests/test_a.c",
                    "(cd src)&&sed -i s/1/2/ tests/test_a.c", "make;(rm tests/test_a.c)",
                    "make > >(tee tests/test_a.c)"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.guard(bash_call(cmd, IMPL)).returncode, 2)
        for cmd in ("make;>build.log", "(make)>/tmp/log;cat tests/test_a.c", "make&&cat<tests/test_a.c",
                    "diff <(cat tests/test_a.c) src/a.c", "echo $((1>0));cat tests/test_a.c"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.guard(bash_call(cmd, IMPL)).returncode, 0)

    def test_every_line_of_a_command_is_read(self):
        make_run(self.root, phase="implement")
        blocked = (
            "make\nrm tests/test_a.c",
            "make\n\n  sed -i s/1/2/ tests/test_a.c\nmake test",
            "make\r\nrm tests/test_a.c",
            "cd tests\nrm test_a.c",
            "make \\\n  test\nrm tests/test_a.c",
            "rm \\\n  tests/test_a.c",
            "echo 'one\ntwo'\nrm tests/test_a.c",
            "make # don't stop\nrm tests/test_a.c",
            "echo a#b $# 'c' # d\nrm tests/test_a.c",
            "cat > src/a.c <<EOF\nint a;\nEOF\nrm tests/test_a.c",
            "cat > src/a.c <<'EOF'\nchar *s = \"it's\";\nEOF\nrm tests/test_a.c",
            "cat <<A <<-\"B C\" > src/a.c\nx\nA\ny\n\tB C\nrm tests/test_a.c",
            "cat > tests/test_a.c <<EOF\nint a;\nEOF",
            "x=$((1<<2))\nrm tests/test_a.c",
            "cat <<<EOF\nrm tests/test_a.c\nEOF",
            "git commit -m \"$(cat <<'EOF'\nfix the 5\" case\nEOF\n)\"\nrm tests/test_a.c",
            "bash -e <<'EOF'\nrm tests/test_a.c\nEOF",
            "if make; then\n  rm tests/test_a.c\nfi",
            "printf $'it\\'s'\nrm tests/test_a.c",
        )
        allowed = (
            "make\ncat tests/test_a.c",
            "echo 'x\nrm tests/test_a.c\n'",
            "echo \"x\nrm tests/test_a.c\"",
            "echo \\\nrm tests/test_a.c",
            "make\n# rm tests/test_a.c\nmake test",
            "make # rm tests/test_a.c > tests/test_a.c",
            "cat > src/a.c <<EOF\nrm tests/test_a.c\necho x > tests/test_a.c\nEOF\nmake",
            "cat > src/a.c <<-'EOF'\n\trm tests/test_a.c\n\tEOF\nmake",
            "git commit -m \"$(cat <<'EOF'\nfix the 5\" case\nrm tests/test_a.c\nEOF\n)\"\nmake",
            "run.sh <<EOF\nrm tests/test_a.c\nEOF",
        )
        for rc, cmds in ((2, blocked), (0, allowed)):
            for cmd in cmds:
                with self.subTest(cmd=cmd):
                    self.assertEqual(self.guard(bash_call(cmd, IMPL)).returncode, rc)

    def test_perl_writes_only_with_the_i_switch(self):
        make_run(self.root, phase="implement")
        for args in ("-i -pe s/1/2/", "-pi -e s/1/2/", "-i.bak -pe s/1/2/", "-0777pi -e s/1/2/", "-Mstrict -pi -e s/1/2/",
                     "-pe s/1/2/ -i", "-I lib -i -pe s/1/2/", "-wpi -Mstrict -e s/1/2/", "-lpi -e s/1/2/"):
            with self.subTest(args=args):
                self.assertEqual(self.guard(bash_call("perl %s tests/test_a.c" % args, IMPL)).returncode, 2)
        for args in ("-Mstrict -ne print", "-Mstrict -MList::Util=first -ne print", "-Ilib -ne print", "-I lib -ne print",
                     "-ne print", "-neprint", "-ne 'print if /-i/'", "-CSi -ne print", "tools/list.pl -i", "-- list.pl -i"):
            with self.subTest(args=args):
                self.assertEqual(self.guard(bash_call("perl %s tests/test_a.c" % args, IMPL)).returncode, 0)

    def test_bash_reads_and_builds_are_allowed(self):
        make_run(self.root, phase="implement")
        for cmd in ("cat tests/test_a.c", "make test", "gcc -o build/t tests/test_a.c src/a.c",
                    "grep -n spec tests/test_a.c > /tmp/out.txt", "cp tests/test_a.c /tmp/copy.c",
                    "make test 2>&1 | tail -20"):
            self.assertEqual(self.guard(bash_call(cmd, IMPL)).returncode, 0, cmd)

    @unittest.skipUnless(shutil.which("bash"), "needs bash")
    def test_launcher(self):
        py_sh = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "py.sh")
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        call = json.dumps(write_call("tests/test_a.c", IMPL))
        r = subprocess.run(["bash", py_sh, "guard_tests.py"], input=call, capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)  # no run: fast path
        make_run(self.root, phase="implement")
        r = subprocess.run(["bash", py_sh, "guard_tests.py"], input=call, capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 2, r.stderr)
        r = subprocess.run(["bash", py_sh, "../x.py"], input=call, capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)

    def test_bad_input_is_ignored(self):
        make_run(self.root, phase="implement")
        r = run_script("guard_tests.py", root=self.root, stdin="not json")
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
