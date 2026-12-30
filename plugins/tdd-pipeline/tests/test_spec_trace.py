"""Tests for scripts/spec_trace.py (which criterion IDs changed and which tests point at them).

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_spec_trace.py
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

BASE = """# MTU parsing

- MTU-001: decimal values from 68 to 65535 are accepted
- MTU-002: values below 68 return -EINVAL
- **MTU-003**: a value of 0 means "use the default"
- MTU-005 (removed): hex values are accepted
"""

CURRENT = """# MTU parsing

- MTU-001: decimal values from 68 to 65535 are accepted
- MTU-002: values below 68 and negative values return -EINVAL
- MTU-003 (removed): a value of 0 means "use the default"
- MTU-004: trailing characters after the number return -EINVAL
- MTU-005: hex values are accepted
"""

TESTS = """/* spec: MTU-001 */
static void test_accepts_range(void) {}
// spec: MTU-002, MTU-003
static void test_zero_and_low(void) {}
"""


class SpecTraceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.run = make_run(self.root, phase="design")
        write(self.run, "spec-base/mtu.md", BASE)
        write(self.root, "specs/mtu.md", CURRENT)
        write(self.root, "tests/test_mtu.c", TESTS)
        write(self.root, "src/mtu.c", "/* spec: MTU-004 is only a comment in source, not a test */\n")

    def tearDown(self):
        self.tmp.cleanup()

    def trace(self, *args):
        r = run_script("spec_trace.py", list(args), root=self.root)
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode, json.loads(r.stdout)

    def test_changes(self):
        rc, out = self.trace()
        self.assertEqual(out["added"], ["MTU-004"])
        self.assertEqual(out["changed"], ["MTU-002"])
        self.assertEqual(out["removed"], ["MTU-003"])
        self.assertEqual(out["reused"], ["MTU-005"])
        self.assertEqual(sorted(out["retest"]), ["tests/test_mtu.c:3 MTU-002", "tests/test_mtu.c:3 MTU-003"])
        self.assertEqual(out["uncovered"], ["MTU-004", "MTU-005"])
        doc = tddlib.read_doc(os.path.join(self.run, "spec-trace.md"))
        self.assertEqual(doc["changed"], ["MTU-002"])
        self.assertEqual(doc["uncovered"], ["MTU-004", "MTU-005"])

    def test_strict_fails_on_reused_id(self):
        rc, _ = self.trace("--strict")
        self.assertEqual(rc, 1)

    def test_deleted_line_counts_as_removed(self):
        write(self.root, "specs/mtu.md", "- MTU-001: decimal values from 68 to 65535 are accepted\n")
        rc, out = self.trace()
        self.assertEqual(sorted(out["removed"]), ["MTU-002", "MTU-003"])
        self.assertEqual(out["deleted_without_mark"], ["MTU-002", "MTU-003"])

    def test_new_spec_file_without_base(self):
        shutil.rmtree(os.path.join(self.run, "spec-base"))
        os.makedirs(os.path.join(self.run, "spec-base"))
        rc, out = self.trace()
        self.assertEqual(out["added"], ["MTU-001", "MTU-002", "MTU-004", "MTU-005"])
        self.assertEqual(out["changed"], [])

    def test_spec_dir_from_task(self):
        os.rename(os.path.join(self.root, "specs"), os.path.join(self.root, "docs-spec"))
        tddlib.set_front_matter_key(os.path.join(self.run, "00-task.md"), "spec_dir", "docs-spec")
        rc, out = self.trace()
        self.assertEqual(out["changed"], ["MTU-002"])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_build_outputs_are_not_read(self):
        tddlib.set_front_matter_key(os.path.join(self.run, "00-task.md"), "test_patterns", ["test/**"])
        write(self.root, "test/mtu.cc", TESTS)
        write(self.root, "build/test/mtu.cc", TESTS)  # test/** matches a test folder at any depth
        write(self.root, "build/test/out.txt", "// spec: MTU-004\n")
        write(self.root, "gen/extra.cc", "// spec: MTU-005\n")
        write(self.root, ".gitignore", "build/\ngen/\n")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        rc, out = self.trace()
        self.assertEqual(out["retest"], ["test/mtu.cc:3 MTU-002", "test/mtu.cc:3 MTU-003"])
        self.assertEqual(out["uncovered"], ["MTU-004", "MTU-005"])
        # A file named in 03-tests.md is a test even if git ignores it.
        tddlib.write_doc(os.path.join(self.run, "03-tests.md"), {"test_files": ["gen/extra.cc"]})
        self.assertEqual(self.trace()[1]["uncovered"], ["MTU-004"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
