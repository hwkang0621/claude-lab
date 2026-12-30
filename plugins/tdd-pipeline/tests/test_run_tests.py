"""Tests for scripts/run_tests.py (red and green checks).

Run from the repository root:  python3 -I plugins/tdd-pipeline/tests/test_run_tests.py
Commands are small shell one-liners so no compiler is needed; the C++ messages come from g++ where it is installed.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import make_run, read, run_script, tddlib, write  # noqa: E402
import run_tests  # noqa: E402


class RunTestsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "tests/test_a.c", "A\n")
        self.run = make_run(self.root, phase="red", task={"build_command": "true"})

    def tearDown(self):
        self.tmp.cleanup()

    def design(self, **front):
        tddlib.write_doc(os.path.join(self.run, "01-design.md"), dict({"status": "ready"}, **front))

    def tests_doc(self, **front):
        tddlib.write_doc(os.path.join(self.run, "03-tests.md"),
                         dict({"test_files": ["tests/test_a.c"]}, **front), "what the tests check")

    def call(self, *args):
        r = run_script("run_tests.py", list(args), root=self.root)
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            self.fail("no JSON on stdout: %r %r" % (r.stdout, r.stderr))
        return r.returncode, out


class RedTest(RunTestsBase):
    def test_failing_new_test_is_red(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="echo 'FAIL: test_rejects_suffix'; exit 1")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (0, "yes"))
        self.assertEqual(tddlib.read_doc(os.path.join(self.run, "03-tests.md"))["red"], "yes")
        self.assertEqual(read(self.run, "03-tests.md").split("---\n", 2)[2], "what the tests check\n")

    def test_red_after_the_review_is_kept_apart(self):
        tddlib.write_doc(os.path.join(self.run, "06-code-review.md"), {"verdict": "fix"})
        self.tests_doc(new_test_command="true", red="yes")
        run_script("run_tests.py", ["red"], root=self.root)
        doc = tddlib.read_doc(os.path.join(self.run, "03-tests.md"))
        self.assertEqual((doc["red"], doc["red_after_review"]), ("yes", "no"))

    def test_passing_new_test_is_not_red(self):
        self.tests_doc(new_test_command="echo all good")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (1, "no"))

    def test_compile_error_is_not_red(self):
        self.tests_doc(new_test_command="echo 'tests/test_a.c:3:5: error: expected ; before }' >&2; exit 2")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (1, "build-error"))

    def test_missing_new_function_counts_as_red(self):
        self.design(new_functions=["parse_mtu_strict"])
        self.tests_doc(new_test_command="echo \"test_a.c:(.text+0x1f): undefined reference to \\`parse_mtu_strict'\"; exit 1")
        rc, out = self.call("red")
        self.assertEqual((rc, out["red"]), (0, "yes"))

    def test_missing_other_function_is_build_error(self):
        self.design(new_functions=["parse_mtu_strict"])
        self.tests_doc(new_test_command="echo \"undefined reference to \\`parse_mtu_typo'\"; exit 1")
        rc, out = self.call("red")
        self.assertEqual(out["red"], "build-error")

    def test_build_failure_is_build_error(self):
        self.design(build_command="echo 'src/a.c:1:1: error: unknown type' >&2; exit 2")
        self.tests_doc(new_test_command="exit 1")
        rc, out = self.call("red")
        self.assertEqual(out["red"], "build-error")

    def test_falls_back_to_test_command(self):
        self.design(test_command="exit 1")
        self.tests_doc()
        rc, out = self.call("red")
        self.assertEqual(out["red"], "yes")

    def test_no_command_at_all(self):
        self.tests_doc()
        rc, out = self.call("red")
        self.assertEqual(rc, 2)
        self.assertIn("test command", out["error"])


class ClassifyCppTest(unittest.TestCase):
    """A missing new C++ method is red; anything else that does not build is not."""

    MISSING = (
        "t.cc:3:5: error: 'class net::Timer' has no member named 'stopAll'; did you mean 'stop'?",
        "t.cc:3:5: error: \u2018class net::Timer\u2019 has no member named \u2018stopAll\u2019",
        "t.cc:3:11: error: 'stopAll' is not a member of 'net::Timer'",
        "/usr/bin/ld: t.o: in function `main':\nt.cc:(.text+0x23): undefined reference to `net::Timer::stopAll(int)'\n"
        "collect2: error: ld returned 1 exit status",
        "t.cc:(.text+0x23): undefined reference to `void net::Box<int, char>::stopAll<int>(int)'",
        "t.cc:2:23: error: 'void Fake::stopAll()' marked 'override', but does not override\n"
        "t.cc:3:5: error: 'struct Timer' has no member named 'stopAll'",
    )

    def test_missing_new_method_is_red(self):
        for out in self.MISSING:
            for name in ("stopAll", "Timer::stopAll", "void net::Timer::stopAll(int)"):
                with self.subTest(out=out, name=name):
                    self.assertEqual(run_tests.classify_red(out, [name]), "yes")

    def test_template_method_name_strips_template_args(self):
        for name in ("Box<int>::stopAll", "void net::Box<int, char>::stopAll<int>(int)",
                     "void net::Box<std::pair<int, int>>::stopAll<int>(int)"):
            with self.subTest(name=name):
                self.assertEqual(run_tests.bare_name(name), "stopAll")
        out = "t.cc:(.text+0x23): undefined reference to `void net::Box<int, char>::stopAll<int>(int)'"
        self.assertEqual(run_tests.classify_red(out, ["void net::Box<int, char>::stopAll<int>(int)"]), "yes")
        other = "t.cc:3:5: error: 'class net::Box<int>' has no member named 'int'"
        self.assertEqual(run_tests.classify_red(other, ["Box<int>::stopAll<int>"]), "build-error")

    def test_missing_method_that_is_not_new_is_a_build_error(self):
        for out in self.MISSING:
            with self.subTest(out=out):
                self.assertEqual(run_tests.classify_red(out, ["Timer"]), "build-error")
                other = out + "\nt.cc:4:5: error: 'class net::Timer' has no member named 'stopAl'"
                self.assertEqual(run_tests.classify_red(other, ["stopAll"]), "build-error")

    def test_file_named_after_the_method_does_not_hide_an_error(self):
        out = ("tests/test_stop.cc:3:5: error: 'class Timer' has no member named 'stop'\n"
               "tests/test_stop.cc:9:3: error: expected ';' before '}' token")
        self.assertEqual(run_tests.classify_red(out, ["stop"]), "build-error")
        self.assertEqual(run_tests.classify_red(out.splitlines()[0], ["stop"]), "yes")

    def test_part_of_another_word_does_not_hide_an_error(self):
        out = ("t.c:3:5: error: implicit declaration of function 'set' [-Werror=implicit-function-declaration]\n"
               "t.c:4:5: error: 'struct s' has no member named 'offset'")
        self.assertEqual(run_tests.classify_red(out, ["set"]), "build-error")
        out = ("t.c:3:5: error: implicit declaration of function 'set' [-Werror=implicit-function-declaration]\n"
               "t.c:4:5: error: invalid operands to binary + (have 'offset_t' and 'char *')")
        self.assertEqual(run_tests.classify_red(out, ["set"]), "build-error")

    def test_follow_up_message_about_the_new_function_is_still_red(self):
        out = ("t.c:3:5: error: implicit declaration of function 'parse' [-Werror=implicit-function-declaration]\n"
               "t.c:3:5: error: nested extern declaration of 'parse' [-Werror=nested-externs]")
        self.assertEqual(run_tests.classify_red(out, ["parse"]), "yes")

    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_real_gcc_messages(self):
        rule = "struct Timer { int stop(); int declared(); static int count(); };\n"
        cases = (
            ("Timer r; return r.stopAll();", "stopAll", "yes"),
            ("Timer r, *p = &r; return p->stopAll();", "stopAll", "yes"),
            ("return Timer::stopAll();", "stopAll", "yes"),
            ("Timer r; return r.declared();", "Timer::declared", "yes"),
            ("Timer r; return r.stopAll() + r.stopAl();", "stopAll", "build-error"),
            ("Timer r; return r.stop(1);", "stop", "build-error"),  # changed arguments: not a new function
        )
        env = dict(os.environ, LC_ALL="C")
        with tempfile.TemporaryDirectory() as d:
            for body, new, expected in cases:
                src = write(d, "t.cc", rule + "int main() { " + body + " }\n")
                r = subprocess.run(["g++", src, "-o", os.path.join(d, "t")], capture_output=True, text=True, env=env)
                self.assertNotEqual(r.returncode, 0, body)
                with self.subTest(body=body):
                    self.assertEqual(run_tests.classify_red(r.stderr, [new]), expected, r.stderr)


class GreenTest(RunTestsBase):
    def test_pass_writes_result(self):
        self.design(test_command="echo old ok")
        self.tests_doc(new_test_command="echo new ok")
        rc, out = self.call("green")
        self.assertEqual((rc, out["status"]), (0, "pass"))
        res = tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res["round"], 1)
        self.assertEqual(res["failed"], [])

    def test_fail_lists_names_and_cuts_output(self):
        noise = "; ".join("echo line%d" % i for i in range(200))
        self.design(test_command="echo old ok")
        self.tests_doc(new_test_command=noise + "; echo 'FAIL: test_rejects_suffix'; "
                       "echo 'not ok 3 - rejects negative'; echo '[  FAILED  ] Mtu.Range'; exit 1")
        rc, out = self.call("green")
        self.assertEqual((rc, out["status"]), (1, "fail"))
        doc = read(self.run, "05-test-result.md")
        res = tddlib.parse_front_matter(doc)[0]
        self.assertEqual(res["failed"], ["test_rejects_suffix", "rejects negative", "Mtu.Range"])
        self.assertLessEqual(len(doc.split("---\n", 2)[2].splitlines()), 60)
        self.assertEqual(self.call("green")[1]["round"], 2)
        self.assertTrue(os.listdir(os.path.join(self.run, "logs")))

    def test_old_suite_failure_is_a_regression(self):
        self.design(test_command="echo 'FAIL: test_old_case'; exit 1")
        self.tests_doc(new_test_command="echo new ok")
        rc, out = self.call("green")
        res = tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))
        self.assertEqual(res["status"], "fail")
        self.assertEqual(res["regressions"], ["test_old_case"])

    def test_description_instead_of_command_is_an_error_not_a_failed_round(self):
        self.design(test_command="build lib/ then compile a small C test")
        self.tests_doc(new_test_command="echo new ok")
        rc, out = self.call("green")
        self.assertEqual(rc, 2)
        self.assertIn("not a shell command", out["error"])
        self.assertIn("01-design.md test_command", out["error"])
        self.assertFalse(os.path.exists(os.path.join(self.run, "05-test-result.md")))
        self.assertNotIn("green_rounds", tddlib.load_counters(self.run))

    def test_tampered_tests_are_restored_and_fail_the_round(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="true")
        self.assertEqual(run_script("snapshot_tests.py", ["snapshot"], root=self.root).returncode, 0)
        write(self.root, "tests/test_a.c", "weakened\n")
        rc, out = self.call("green")
        self.assertEqual(out["status"], "fail")
        self.assertEqual(read(self.root, "tests/test_a.c"), "A\n")
        res = tddlib.read_doc(os.path.join(self.run, "05-test-result.md"))
        self.assertEqual(res["restored_tests"], ["tests/test_a.c"])

    def test_timeout(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="sleep 5")
        rc, out = self.call("green", "--timeout", "1")
        self.assertEqual(out["status"], "fail")
        self.assertIn("timed out", read(self.run, "05-test-result.md"))

    def test_report_line(self):
        self.design(test_command="true")
        self.tests_doc(new_test_command="true")
        self.call("green")
        r = run_script("run_tests.py", ["summary"], root=self.root)
        self.assertIn("status=pass", r.stdout)


class ExcerptTest(unittest.TestCase):
    def _build_noise(self, count=80):
        return (["cc -Wall -Werror -c lib/error.c -o lib/error.lo",
                 "cc -Wall -Werror -c lib/strerror.c -o lib/strerror.lo"]
                + ["cc -Wall -c lib/file%d.c -o lib/file%d.lo" % (i, i) for i in range(count)])

    def test_prefers_compiler_error_over_werror_and_error_filename(self):
        lines = self._build_noise() + [
            "tests/test-hdr.c:12:5: error: unknown type name 'foo_t'",
            "make[2]: *** [Makefile:40: tests/test-hdr.o] Error 1",
        ]
        got = run_tests.excerpt("\n".join(lines))
        self.assertIn("tests/test-hdr.c:12:5: error: unknown type name 'foo_t'", got)
        self.assertIn("make[2]: *** [Makefile:40: tests/test-hdr.o] Error 1", got)
        self.assertNotIn("cc -Wall -Werror -c lib/error.c -o lib/error.lo", got)
        self.assertLessEqual(len(got), run_tests.EXCERPT_LINES)

    def test_prefers_make_failure_over_werror_and_error_filename(self):
        lines = self._build_noise() + [
            "missing exported symbol nl_foo",
            "make[2]: *** [Makefile:80: check-headers] Error 1",
        ]
        got = run_tests.excerpt("\n".join(lines))
        self.assertIn("missing exported symbol nl_foo", got)
        self.assertIn("make[2]: *** [Makefile:80: check-headers] Error 1", got)

    def test_tightened_first_problem_skips_werror_and_error_filename(self):
        lines = self._build_noise() + ["ERROR: header check failed"]
        got = run_tests.excerpt("\n".join(lines))
        self.assertIn("ERROR: header check failed", got)
        self.assertNotIn("cc -Wall -Werror -c lib/error.c -o lib/error.lo", got)

    def test_prefers_strong_fail_over_earlier_error_colon_line(self):
        lines = (["checking error: benign log before build"]
                 + ["cc -c lib/file%d.c" % i for i in range(60)]
                 + ["FAIL: test_bond_parse"])
        got = run_tests.excerpt("\n".join(lines))
        self.assertIn("FAIL: test_bond_parse", got)
        self.assertNotIn("checking error: benign log before build", got)

    def test_falls_back_to_tail_when_only_werror_and_filenames_match(self):
        lines = self._build_noise() + ["unexpected check exit"]
        got = run_tests.excerpt("\n".join(lines))
        self.assertEqual(got[-1], "unexpected check exit")
        self.assertEqual(len(got), run_tests.EXCERPT_LINES)

    def test_keeps_first_strong_error_when_followed_by_make_line(self):
        lines = (["src/a.c:10:5: error: bad token"]
                 + ["more output %d" % i for i in range(60)]
                 + ["make: *** [Makefile:10: all] Error 2"])
        got = run_tests.excerpt("\n".join(lines))
        self.assertIn("src/a.c:10:5: error: bad token", got)

    def _asan_report(self):
        """The shape of a real report: the error line, short stacks, then a long shadow memory dump."""
        return (["=" * 65,
                 "==101==ERROR: AddressSanitizer: heap-use-after-free on address 0x502000000014",
                 "READ of size 4 at 0x502000000014 thread T0",
                 "    #0 0x55d0c0de0001 in use_item src/item.c:6",
                 "    #1 0x55d0c0de0002 in main tests/test_item.c:7"]
                + ["  0x502000000%03x: fa fa fa fa fa fa fa fa" % (i * 16) for i in range(50)]
                + ["==101==ABORTING"])

    def test_keeps_address_sanitizer_error_before_make_line(self):
        for noise in ([], self._build_noise()):
            with self.subTest(noise_lines=len(noise)):
                lines = noise + self._asan_report() + ["make: *** [Makefile:3: check] Error 1"]
                got = run_tests.excerpt("\n".join(lines))
                self.assertIn("==101==ERROR: AddressSanitizer: heap-use-after-free on address 0x502000000014", got)
                self.assertIn("    #0 0x55d0c0de0001 in use_item src/item.c:6", got)
                self.assertLessEqual(len(got), run_tests.EXCERPT_LINES)

    def test_keeps_first_line_of_other_sanitizer_reports(self):
        for first in ("==102==ERROR: LeakSanitizer: detected memory leaks",
                      "WARNING: ThreadSanitizer: data race (pid=103)",
                      "==104==WARNING: MemorySanitizer: use-of-uninitialized-value",
                      "src/calc.c:3:40: runtime error: signed integer overflow"):
            with self.subTest(first=first):
                lines = (self._build_noise() + [first] + ["    detail %d" % i for i in range(30)]
                         + ["make: *** [Makefile:3: check] Error 1"])
                self.assertIn(first, run_tests.excerpt("\n".join(lines)))

    def test_sanitizer_build_options_are_not_a_problem(self):
        options = ["-- AddressSanitizer: ON", "UndefinedBehaviorSanitizer: enabled",
                   "cc -g -fsanitize=address,undefined -c src/item.c -o src/item.o"]
        lines = options + self._build_noise() + ["FAIL: test_item"]
        got = run_tests.excerpt("\n".join(lines))
        self.assertIn("FAIL: test_item", got)
        for line in options:
            self.assertNotIn(line, got)

    def test_keeps_first_valgrind_error_before_make_line(self):
        for first in ("==201== Invalid read of size 4",
                      "==201== Invalid free() / delete / delete[] / realloc()",
                      "==201== Mismatched free() / delete / delete []",
                      "==201== Conditional jump or move depends on uninitialised value(s)",
                      "==201== Use of uninitialised value of size 8",
                      "==201== Syscall param write(buf) points to uninitialised byte(s)",
                      "==201== Source and destination overlap in memcpy(0x1, 0x2, 8)",
                      "==201== Jump to the invalid address stated on the next line",
                      "==201== Argument 'size' of function malloc has a fishy (possibly negative) value: -5",
                      "==201== 1,016 (16 direct, 1,000 indirect) bytes in 1 blocks are definitely lost in loss record 2 of 2",
                      "==201== Possible data race during write of size 4 at 0x10C014 by thread #3"):
            with self.subTest(first=first):
                lines = (self._build_noise() + ["==201== Memcheck, a memory error detector", first]
                         + ["==201==    by 0x1091%02x: step (src/item.c:%d)" % (i, i) for i in range(30)]
                         + ["make: *** [Makefile:3: check] Error 9"])
                self.assertIn(first, run_tests.excerpt("\n".join(lines)))

    def test_clean_valgrind_run_is_not_a_problem(self):
        clean = ["==202== Memcheck, a memory error detector",
                 "==202== LEAK SUMMARY:",
                 "==202==    definitely lost: 0 bytes in 0 blocks",
                 "==202== ERROR SUMMARY: 0 errors from 0 contexts (suppressed: 0 from 0)"]
        got = run_tests.excerpt("\n".join(clean + self._build_noise() + ["FAIL: test_item"]))
        self.assertIn("FAIL: test_item", got)
        for line in clean:
            self.assertNotIn(line, got)


if __name__ == "__main__":
    unittest.main(verbosity=2)
