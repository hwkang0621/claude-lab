"""Tests for the c-format-guard hook scripts (scripts/format.sh, scripts/cppcheck-commit.sh).

Run from the repository root:  python3 -I plugins/c-tooling/tests/test_hooks.py
Windows paths are simulated with a stand-in `cygpath` on PATH that maps Z:\\... into a temp folder, and
cppcheck with a stand-in that reports one finding, so the tests run on any Linux or macOS machine.
Which lines get formatted is tested with the real clang-format, and skipped where it isn't installed.
"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
BASH = shutil.which("bash")
HAVE_JQ = shutil.which("jq") is not None
HAVE_GIT = shutil.which("git") is not None
HAVE_CLANG_FORMAT = shutil.which("clang-format") is not None


def _write_exe(path, body):
    with open(path, "w") as fh:
        fh.write("#!/usr/bin/env bash\n" + body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class Sandbox:
    """A temp root, a bin/ folder put first on PATH, and a fake cygpath mapping Z:\\x\\y to <root>/x/y."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.bin = os.path.join(self.root, "bin")
        os.mkdir(self.bin)
        _write_exe(os.path.join(self.bin, "cygpath"),
                   'p="${2#?:}"; p="${p//\\\\//}"; printf "%s" "' + self.root + '$p"\n')

    def env(self):
        return dict(os.environ, PATH=self.bin + os.pathsep + os.environ.get("PATH", ""))

    def run(self, script, payload, cwd):
        return subprocess.run([BASH, os.path.join(SCRIPTS, script)], input=json.dumps(payload).encode(),
                              capture_output=True, env=self.env(), cwd=cwd)

    def close(self):
        self.tmp.cleanup()


@unittest.skipUnless(BASH and HAVE_JQ, "needs bash and jq")
class FormatHookWindowsPathTest(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()
        # Stand-in clang-format: rewrite the file so the hook sees a change.
        _write_exe(os.path.join(self.sb.bin, "clang-format"),
                   'for a in "$@"; do f="$a"; done; printf "int main(void)\\n{\\n    return 0;\\n}\\n" > "$f"\n')
        self.proj = os.path.join(self.sb.root, "proj")
        os.makedirs(os.path.join(self.proj, "sub"))
        with open(os.path.join(self.proj, ".clang-format"), "w") as fh:
            fh.write("BasedOnStyle: LLVM\n")
        self.src = os.path.join(self.proj, "sub", "a.c")
        with open(self.src, "w") as fh:
            fh.write("int main(void){return 0;}\n")
        self.elsewhere = os.path.join(self.sb.root, "elsewhere")
        os.mkdir(self.elsewhere)

    def tearDown(self):
        self.sb.close()

    def test_backslash_path_finds_style_beside_the_file(self):
        # The hook runs from a folder without .clang-format; the style file is two levels above the file.
        proc = self.sb.run("format.sh", {"tool_input": {"file_path": "Z:\\proj\\sub\\a.c"},
                                           "tool_response": {"type": "create", "structuredPatch": []}}, self.elsewhere)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(self.src) as fh:
            self.assertIn("    return 0;", fh.read())
        out = json.loads(proc.stdout)
        self.assertIn("Z:\\proj\\sub\\a.c", out["hookSpecificOutput"]["additionalContext"])

    def test_posix_path_unchanged(self):
        proc = self.sb.run("format.sh", {"tool_input": {"file_path": self.src},
                                           "tool_response": {"type": "create", "structuredPatch": []}}, self.elsewhere)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(self.src) as fh:
            self.assertIn("    return 0;", fh.read())


def _hunk(new_start, *lines):
    """One structuredPatch hunk as Claude Code sends it in tool_response (old* fields are not used by the hook)."""
    return {"oldStart": new_start, "oldLines": 0, "newStart": new_start,
            "newLines": sum(1 for line in lines if line[0] in " +"), "lines": list(lines)}


@unittest.skipUnless(BASH and HAVE_JQ and HAVE_CLANG_FORMAT, "needs bash, jq and clang-format")
class FormatChangedLinesTest(unittest.TestCase):
    """Real clang-format; every line of the file is badly formatted, so any line it touches shows."""

    LINES = ["int  a;", "int  b;", "int  c;", "int  d;", "int  e;", "int  f;", "int  g;", "int  h;"]

    def setUp(self):
        self.sb = Sandbox()
        with open(os.path.join(self.sb.root, ".clang-format"), "w") as fh:
            fh.write("BasedOnStyle: LLVM\n")
        self.src = os.path.join(self.sb.root, "a.c")

    def tearDown(self):
        self.sb.close()

    def hook(self, response, lines=None, eol="\n"):
        """Write `lines`, run the hook on that file and return (lines afterwards, stdout)."""
        with open(self.src, "w", newline="") as fh:
            fh.write("".join(line + eol for line in (lines or self.LINES)))
        payload = {"tool_input": {"file_path": self.src}}
        if response is not None:
            payload["tool_response"] = response
        proc = self.sb.run("format.sh", payload, self.sb.root)
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        with open(self.src, newline="") as fh:
            text = fh.read()
        self.assertTrue(text.endswith(eol))
        return text.split(eol)[:-1], proc.stdout.decode()

    def test_only_the_edited_lines_are_formatted(self):
        after, out = self.hook({"structuredPatch": [_hunk(1, " int  a;", " int  b;", "-int  x;", "+int  c;", "+int  d;",
                                                          " int  e;", " int  f;", " int  g;")]})
        self.assertEqual(after, ["int  a;", "int  b;", "int c;", "int d;", "int  e;", "int  f;", "int  g;", "int  h;"])
        self.assertIn(self.src, json.loads(out)["hookSpecificOutput"]["additionalContext"])

    def test_every_hunk_is_formatted(self):
        after, _ = self.hook({"structuredPatch": [
            _hunk(1, "-int  x;", "+int  a;", " int  b;", "-int  x;", "+int  c;", " int  d;"),
            _hunk(6, " int  f;", " int  g;", "-int  x;", "+int  h;")]})
        self.assertEqual(after, ["int a;", "int  b;", "int c;", "int  d;", "int  e;", "int  f;", "int  g;", "int h;"])

    def test_new_file_is_formatted_whole(self):
        after, _ = self.hook({"type": "create", "structuredPatch": []})
        self.assertEqual(after, [line.replace("  ", " ") for line in self.LINES])

    def test_edit_that_only_deletes_changes_nothing(self):
        after, out = self.hook({"structuredPatch": [_hunk(1, " int  a;", "-int  x;", " int  b;", " int  c;")]})
        self.assertEqual((after, out), (self.LINES, ""))

    def test_nothing_is_formatted_when_the_changed_lines_are_unknown(self):
        # No tool_response, an error text, an overwrite whose diff Claude Code skipped, a patch-less response.
        for response in (None, "error", {"type": "update", "structuredPatch": []}, {"filePath": self.src}):
            with self.subTest(response=response):
                self.assertEqual(self.hook(response), (self.LINES, ""))

    def test_missing_final_newline_marker_is_not_counted_as_a_line(self):
        after, _ = self.hook({"structuredPatch": [_hunk(6, " int  f;", "-int  x;", "\\ No newline at end of file",
                                                        "+int  g;", "+int  h;", "\\ No newline at end of file")]})
        self.assertEqual(after, self.LINES[:6] + ["int g;", "int h;"])

    def test_crlf_file_keeps_its_line_ends(self):
        after, _ = self.hook({"structuredPatch": [_hunk(1, " int  a;", "-int  x;", "+int  b;", " int  c;")]}, eol="\r\n")
        self.assertEqual(after, ["int  a;", "int b;"] + self.LINES[2:])

    def test_jq_that_ends_lines_with_crlf(self):
        # jq.exe on Windows writes \r\n.
        _write_exe(os.path.join(self.sb.bin, "jq"),
                   '"%s" "$@" | if [[ "$*" == *structuredPatch* ]]; then sed "s/$/\\r/"; else cat; fi\n'
                   % shutil.which("jq"))
        after, _ = self.hook({"structuredPatch": [_hunk(1, "-int  x;", "+int  a;", " int  b;", "+int  c;")]})
        self.assertEqual(after, ["int a;", "int  b;", "int c;"] + self.LINES[3:])


@unittest.skipUnless(BASH and HAVE_JQ and HAVE_GIT, "needs bash, jq and git")
class CppcheckHookWindowsPathTest(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()
        _write_exe(os.path.join(self.sb.bin, "cppcheck"),
                   'echo "a.c:1: error: demo finding [demoId]"; exit 1\n')
        self.repo = os.path.join(self.sb.root, "repo")
        os.mkdir(self.repo)
        git = ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.org"]
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        with open(os.path.join(self.repo, "a.c"), "w") as fh:
            fh.write("int main(void) { return 0; }\n")
        subprocess.run(git + ["add", "a.c"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "init"], check=True)
        with open(os.path.join(self.repo, "a.c"), "a") as fh:
            fh.write("/* changed */\n")
        self.elsewhere = os.path.join(self.sb.root, "elsewhere")
        os.mkdir(self.elsewhere)

    def tearDown(self):
        self.sb.close()

    def test_windows_cwd_is_checked(self):
        proc = self.sb.run("cppcheck-commit.sh", {"tool_input": {"command": "git commit -m x"}, "cwd": "Z:\\repo"},
                           self.elsewhere)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn(b"demo finding", proc.stderr)

    def test_windows_dash_c_dir_is_checked(self):
        proc = self.sb.run("cppcheck-commit.sh", {"tool_input": {"command": "git -C Z:\\repo commit -m x"},
                                                 "cwd": "Z:\\elsewhere"}, self.elsewhere)
        self.assertEqual(proc.returncode, 2, proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
