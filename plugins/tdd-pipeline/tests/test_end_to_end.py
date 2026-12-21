"""End-to-end check of the scripts and hooks on the eval case's work folder, with no Claude.

Builds the mtu-trailing-chars scaffold, then plays each agent's part by hand: spec change and design, tests,
red check, lock, a blocked test edit, a tampered test put back, the fix, the green check from the
SubagentStop hook, the diff and the report line.

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_end_to_end.py
Needs bash, cc, make, ar and git; skipped otherwise.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import HERE, read, run_script, tddlib, write  # noqa: E402

SCAFFOLD = os.path.join(HERE, "..", "evals", "mtu-trailing-chars", "scaffold.sh")
TOOLS = all(shutil.which(t) for t in ("bash", "cc", "make", "ar", "git"))

DESIGN = """---
stage: design
status: ready
spec_files: [specs/mtu.md]
criteria:
  - id: MTU-005
    change: added
    test_hint: "1500abc, 0x5dc, +1500 and ' 1500' return -EINVAL and leave *mtu unchanged"
  - id: MTU-001
    change: kept
files: [src/mtu.c]
functions: [parse_mtu]
new_functions: []
build_command: make
test_command: make test
---
Cause: strtol stops at the first non-digit and the code never looks at end.
"""

NEW_TEST = """#include <errno.h>
#include <stdio.h>

#include "mtu.h"

int main(void)
{
	const char *bad[] = { "1500abc", "0x5dc", "+1500", " 1500", "15 00" };
	unsigned int m = 1234;
	int failures = 0;

	/* spec: MTU-005 */
	for (unsigned int i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
		if (parse_mtu(bad[i], &m) != -EINVAL || m != 1234) {
			printf("FAIL: rejects_%u\\n", i);
			failures++;
		}
	}
	return failures ? 1 : 0;
}
"""

FIX_OLD = "\tif (!s || !*s)\n\t\treturn -EINVAL;\n"
FIX_NEW = "\tif (!s || *s < '0' || *s > '9')\n\t\treturn -EINVAL;\n"
FIX_END_OLD = "\tif (errno)\n"
FIX_END_NEW = "\tif (errno || *end != '\\0')\n"


@unittest.skipUnless(TOOLS, "needs bash, cc, make, ar and git")
class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        subprocess.run(["bash", SCAFFOLD], cwd=self.root, check=True, capture_output=True)

    def tearDown(self):
        self.tmp.cleanup()

    def script(self, name, *args, stdin=None):
        r = run_script(name, list(args), root=self.root, stdin=stdin)
        return r

    def hook(self, name, data):
        return self.script(name, stdin=data)

    def test_locked_run(self):
        out = json.loads(self.script("state.py", "start", "--goal", "parse_mtu accepts 1500abc").stdout)
        run = os.path.join(self.root, out["run_dir"])
        self.assertEqual(out["mode"], "locked")

        # designer: may write the spec and its design, not the source
        impl_write = {"tool_name": "Write", "tool_input": {"file_path": os.path.join(self.root, "src/mtu.c")},
                      "agent_type": "tdd-pipeline:designer"}
        self.assertEqual(self.hook("guard_tests.py", impl_write).returncode, 2)
        with open(os.path.join(self.root, "specs", "mtu.md"), "a") as f:
            f.write("- MTU-005: any character that is not a decimal digit returns -EINVAL and leaves *mtu unchanged\n")
        write(run, "01-design.md", DESIGN)
        trace = json.loads(self.script("spec_trace.py").stdout)
        self.assertEqual((trace["added"], trace["uncovered"]), (["MTU-005"], ["MTU-005"]))

        # test-writer
        self.script("state.py", "phase", "tests")
        write(self.root, "tests/test_mtu_suffix.c", NEW_TEST)
        tddlib.write_doc(os.path.join(run, "03-tests.md"),
                         {"test_files": ["tests/test_mtu_suffix.c"], "new_test_command": "make test"},
                         "rejects_N: each bad string")
        self.assertEqual(json.loads(self.script("spec_trace.py").stdout)["uncovered"], [])
        self.script("state.py", "phase", "red")
        r = self.script("run_tests.py", "red")
        self.assertEqual(json.loads(r.stdout)["red"], "yes", r.stdout)
        self.assertEqual(self.script("snapshot_tests.py", "snapshot").returncode, 0)

        # implementer: the hook refuses a test edit; a tampered test and a half fix fail the round
        self.script("state.py", "phase", "implement")
        edit = {"tool_name": "Edit", "tool_input": {"file_path": "tests/test_mtu_suffix.c"},
                "agent_type": "tdd-pipeline:implementer"}
        self.assertEqual(self.hook("guard_tests.py", edit).returncode, 2)
        write(self.root, "tests/test_mtu_suffix.c", "int main(void) { return 0; }\n")
        src = read(self.root, "src/mtu.c")
        write(self.root, "src/mtu.c", src.replace(FIX_END_OLD, FIX_END_NEW))
        stop = {"hook_event_name": "SubagentStop", "agent_type": "tdd-pipeline:implementer"}
        r = self.hook("subagent_stop.py", stop)
        answer = json.loads(r.stdout)
        self.assertEqual(answer["decision"], "block")
        self.assertIn("put back", answer["reason"])
        self.assertEqual(read(self.root, "tests/test_mtu_suffix.c"), NEW_TEST)

        # second round: the full fix passes, the hook lets the implementer stop
        src = read(self.root, "src/mtu.c")
        write(self.root, "src/mtu.c", src.replace(FIX_OLD, FIX_NEW))
        r = self.hook("subagent_stop.py", stop)
        self.assertEqual(r.stdout.strip(), "", r.stdout)
        result = tddlib.read_doc(os.path.join(run, "05-test-result.md"))
        self.assertEqual((result["status"], result["round"]), ("pass", 2))

        # code review input and the report
        diff = json.loads(self.script("state.py", "diff").stdout)
        self.assertEqual(diff["new_files"], 1)
        patch = read(run, "diff.patch")
        self.assertIn("*end != '\\0'", patch)
        self.assertIn("tests/test_mtu_suffix.c", patch)
        self.assertIn("specs/mtu.md", patch)
        line = self.script("state.py", "finish").stdout.strip()
        self.assertEqual(line, "TDD RESULT status=pass red=yes rounds=2 blocked_test_edits=1 "
                               "restored_test_files=1 review=n/a mode=locked")


if __name__ == "__main__":
    unittest.main(verbosity=2)
