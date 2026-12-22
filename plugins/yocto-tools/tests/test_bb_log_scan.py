"""Unit tests for skills/bitbake-helper/scripts/bb_log_scan.py.

Run from the repository root:  python3 -I plugins/yocto-tools/tests/test_bb_log_scan.py
All log lines below are synthetic; recipe and layer names are made up.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "skills", "bitbake-helper", "scripts", "bb_log_scan.py")
sys.path.insert(0, os.path.dirname(SCRIPT))

import bb_log_scan  # noqa: E402

WORK = "/home/dev/build/tmp/work/cortexa53-poky-linux/netcfgd/1.0-r0"
RECIPE = "/home/dev/layers/meta-example/recipes-connectivity/netcfgd/netcfgd_1.0.bb"

PSEUDO = f"""\
NOTE: Executing Tasks
ERROR: netcfgd-1.0-r0 do_package: Fatal errors occurred in subprocesses:
abort()ing pseudo client by server request. See https://wiki.yoctoproject.org/wiki/Pseudo_Abort for more details on this.
pseudo: path mismatch [2 links]: ino 4459311 db '{WORK}/package/usr/sbin/netcfgd' req '{WORK}/image/usr/sbin/netcfgd'.
ERROR: Logfile of failure stored in: {WORK}/temp/log.do_package.31337
ERROR: Task ({RECIPE}:do_package) failed with exit code '1'
NOTE: Tasks Summary: Attempted 2861 tasks of which 2851 didn't need to be rerun and 1 failed.

Summary: 1 task failed:
  {RECIPE}:do_package
"""

COMPILE_CONSOLE = """\
ERROR: netcfgd-1.0-r0 do_compile: oe_runmake failed
ERROR: netcfgd-1.0-r0 do_compile: ExecutionError('{work}/temp/run.do_compile.4242', 1, None, None)
ERROR: Logfile of failure stored in: {log}
ERROR: Task ({recipe}:do_compile) failed with exit code '1'
"""

COMPILE_LOG = """\
DEBUG: Executing shell function do_compile
NOTE: make -j 8 CC=aarch64-poky-linux-gcc
aarch64-poky-linux-gcc -Wall -Werror -c -o src/main.o src/main.c
src/link.c:12:10: fatal error: netlink/netlink.h: No such file or directory
   12 | #include <netlink/netlink.h>
compilation terminated.
make: *** [Makefile:20: src/link.o] Error 1
ERROR: oe_runmake failed
"""

CONF = """\
# local.conf excerpt
INHERIT += "externalsrc"
EXTERNALSRC_pn-netcfgd = "/home/dev/src/netcfgd"
IMAGE_INSTALL_append = " netcfgd"
"""

CONF_NEW_NO_INHERIT = 'EXTERNALSRC:pn-netcfgd = "src/netcfgd"\n'

TWO_FAILURES = """\
ERROR: libexample-native-1.0-r0 do_compile: ExecutionError('/w/run.do_compile.1', 1, None, None)
ERROR: Logfile of failure stored in: /w/libexample-native/1.0-r0/temp/log.do_compile.1
Log data follows:
""" + "".join("| ../src/bind.hpp:%d:33: error: 'std::int64_t' has not been declared\n" % n for n in range(100, 112)) + """\
|   100 |     void fail(const char *m) { printf("bind error: %s", m); }
NOTE: recipe libexample-native-1.0-r0: task do_compile: Failed
ERROR: Task (virtual:native:/layers/meta-example/recipes-example/libexample/libexample_1.0.bb:do_compile) failed with exit code '1'
ERROR: webviewer-2.0-r0 do_compile: ExecutionError('/w/run.do_compile.2', 2, None, None)
ERROR: Logfile of failure stored in: /w/webviewer/2.0-r0/temp/log.do_compile.2
Log data follows:
|  1:20.37 30 |     write!(f, "Integer parsing error: {}", e)
|  1:40.00      Running `rustc --crate-name demo --cfg feature="log error: no" --out-dir x`
|  1:58.05   process didn't exit successfully: `rustc """ + "--cfg feature=x " * 500 + """` (signal: 9, SIGKILL: kill)
|  1:59.07 error: build failed
|  1:59.08 make[1]: *** [rules.mk:413: default] Error 2
NOTE: recipe webviewer-2.0-r0: task do_compile: Failed
"""

PROGRESS = """\
NOTE: Reconnecting to bitbake server...
NOTE: Running setscene task 43 of 889 (virtual:native:/layers/meta/recipes-devtools/pseudo/pseudo_git.bb:do_recipe_qa_setscene)
NOTE: recipe libevent-2.1.13-r0: task do_populate_sysroot_setscene: Started
NOTE: recipe pseudo-native-1.9-r0: task do_compile: Succeeded
| NOTE: Skipping as already exists in sysroot: ['pseudo', 'libgpg-error']
"""

FETCH_RAN = f"NOTE: Running task 1203 of 2861 ({RECIPE}:do_fetch)\n"

DANGLING = """\
ERROR: No recipes available for:
  /home/dev/layers/meta-example/recipes-connectivity/netcfgd/netcfgd_1.4.bbappend
"""

PROVIDES = f"""\
ERROR: Nothing PROVIDES 'libexample-ipc' (but {RECIPE} DEPENDS on or otherwise requires it)
libexample-ipc was skipped: incompatible with machine qemuarm64 (not in COMPATIBLE_MACHINE)
"""

QA = f"""\
ERROR: netcfgd-1.0-r0 do_package_qa: QA Issue: netcfgd: Files/directories were installed but not shipped in any package:
  /usr/lib/netcfgd/plugins/dummy.so
Please set FILES such that these items are packaged. [installed-vs-shipped]
ERROR: netcfgd-1.0-r0 do_package_qa: Fatal QA errors were found, failing task.
"""


def run(text, follow=True):
    return bb_log_scan.result(bb_log_scan.scan([("t", text.splitlines(True))], follow=follow))


def hint_ids(res):
    return [h["hint"] for h in res["hints"]]


class ScanTest(unittest.TestCase):
    def test_pseudo_abort_failed_task(self):
        res = run(PSEUDO)
        self.assertEqual(len(res["failed_tasks"]), 1)
        t = res["failed_tasks"][0]
        self.assertEqual((t["recipe"], t["task"], t["pf"]), ("netcfgd", "do_package", "netcfgd-1.0-r0"))
        self.assertEqual(t["recipe_file"], RECIPE)
        self.assertTrue(t["log"].endswith("log.do_package.31337"))
        self.assertFalse(t["log_readable"])
        self.assertIn("pseudo-abort", hint_ids(res))
        self.assertNotIn("pseudo-other", hint_ids(res))

    def test_follows_task_log_and_finds_first_error(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "log.do_compile.4242")
            with open(log, "w") as fh:
                fh.write(COMPILE_LOG)
            res = run(COMPILE_CONSOLE.format(work=d, log=log, recipe=RECIPE))
            self.assertEqual(res["logs_followed"], [log])
            t = res["failed_tasks"][0]
            self.assertEqual(t["task"], "do_compile")
            self.assertTrue(t["log_readable"])
            first = t["errors"][0]["line"]
            self.assertIn("netlink/netlink.h", first)
            self.assertIn("missing-header", hint_ids(res))
            # -Werror on the compiler command line is not an error.
            self.assertFalse(any("-Werror" in e["line"] for e in t["errors"] + t["last_errors"]))

    def test_errors_are_kept_per_failed_task(self):
        res = run(TWO_FAILURES)
        self.assertEqual([t["recipe"] for t in res["failed_tasks"]], ["libexample-native", "webviewer"])
        lib, web = res["failed_tasks"]
        self.assertEqual(lib["error_count"], 12)
        self.assertIn("'std::int64_t' has not been declared", lib["errors"][0]["line"])
        self.assertEqual(len(lib["errors"]), 1)  # the repeats differ only in line numbers
        self.assertEqual(len(web["errors"]), 2)
        self.assertIn("signal: 9, SIGKILL", web["errors"][0]["line"])
        self.assertLess(len(web["errors"][0]["line"]), 250)
        self.assertIn("error: build failed", web["errors"][1]["line"])
        self.assertEqual(web["last_errors"], [])
        self.assertIn("oom", hint_ids(res))
        self.assertEqual(res["first_errors"], [])

    def test_last_errors_after_harmless_probes(self):
        probes = "".join("| conftest%s.c:1:10: fatal error: %s.h: No such file or directory\n" % (c, c * 3)
                         for c in "abcdefgh")
        res = run("ERROR: netcfgd-1.0-r0 do_configure: configure failed\nLog data follows:\n" + probes
                  + "| configure: error: libnl-3 is required\n"
                  + "NOTE: recipe netcfgd-1.0-r0: task do_configure: Failed\n")
        t = res["failed_tasks"][0]
        self.assertEqual(t["last_errors"][-1]["line"], "configure: error: libnl-3 is required")

    def test_progress_lines_are_not_hints(self):
        res = run(PROGRESS)
        self.assertEqual(hint_ids(res), [])

    def test_no_follow(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "log.do_compile.4242")
            with open(log, "w") as fh:
                fh.write(COMPILE_LOG)
            res = run(COMPILE_CONSOLE.format(work=d, log=log, recipe=RECIPE), follow=False)
            self.assertEqual(res["logs_followed"], [])
            self.assertEqual(res["first_errors"], [])

    def test_only_task_logs_are_followed(self):
        with tempfile.TemporaryDirectory() as d:
            other = os.path.join(d, "notes.txt")
            with open(other, "w") as fh:
                fh.write("fatal error: x.h: No such file or directory\n")
            res = run("ERROR: netcfgd-1.0-r0 do_compile: failed\nERROR: Logfile of failure stored in: %s\n" % other)
            self.assertEqual(res["logs_followed"], [])
            self.assertFalse(res["failed_tasks"][0]["log_readable"])

    def test_old_override_syntax_in_conf(self):
        res = run(CONF)
        ids = hint_ids(res)
        self.assertIn("old-override-in-config", ids)
        ev = [e["line"] for h in res["hints"] if h["hint"] == "old-override-in-config" for e in h["evidence"]]
        self.assertTrue(any("EXTERNALSRC_pn-netcfgd" in e for e in ev))
        self.assertTrue(any("IMAGE_INSTALL_append" in e for e in ev))
        self.assertIn("externalsrc", ids)
        self.assertNotIn("externalsrc-not-inherited", ids)
        # Comments are ignored.
        self.assertFalse(any(e.startswith("#") for e in ev))

    def test_new_syntax_is_not_flagged(self):
        res = run('INHERIT += "externalsrc"\nEXTERNALSRC:pn-netcfgd = "/home/dev/src/netcfgd"\nDEPENDS:append = " libnl"\n')
        self.assertNotIn("old-override-in-config", hint_ids(res))

    def test_externalsrc_not_inherited_and_relative(self):
        ids = hint_ids(run(CONF_NEW_NO_INHERIT))
        self.assertIn("externalsrc-not-inherited", ids)
        self.assertIn("externalsrc-relative", ids)

    def test_externalsrc_not_applied_when_fetch_runs(self):
        self.assertIn("externalsrc-not-applied", hint_ids(run(CONF + FETCH_RAN)))
        self.assertNotIn("externalsrc-not-applied", hint_ids(run(CONF)))

    def test_dangling_bbappend(self):
        self.assertIn("dangling-bbappend", hint_ids(run(DANGLING)))

    def test_missing_provider_and_skip_reason(self):
        ids = hint_ids(run(PROVIDES))
        self.assertIn("missing-provider", ids)
        self.assertIn("recipe-skipped", ids)

    def test_qa_issue(self):
        res = run(QA)
        self.assertIn("qa", hint_ids(res))
        self.assertEqual(res["failed_tasks"][0]["task"], "do_package_qa")

    def test_pf_split_with_dashes_in_name(self):
        self.assertEqual(bb_log_scan.split_pf("example-agent-tools-2.3.1-r4"),
                         ("example-agent-tools", "2.3.1", "r4"))
        self.assertEqual(bb_log_scan.split_pf("weird"), ("weird", None, None))


class CliTest(unittest.TestCase):
    def cli(self, args, stdin):
        return subprocess.run([sys.executable, "-I", SCRIPT] + args, input=stdin,
                              capture_output=True, text=True)

    def test_text_output(self):
        p = self.cli([], PSEUDO)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("netcfgd do_package", p.stdout)
        self.assertIn("pseudo-abort", p.stdout)

    def test_json_output(self):
        p = self.cli(["--json", "-"], PROVIDES)
        self.assertEqual(p.returncode, 0, p.stderr)
        data = json.loads(p.stdout)
        self.assertIn("missing-provider", [h["hint"] for h in data["hints"]])

    def test_nothing_recognised(self):
        p = self.cli([], "hello world\n")
        self.assertEqual(p.returncode, 1)

    def test_missing_file(self):
        p = self.cli(["/nonexistent/build.log"], "")
        self.assertEqual(p.returncode, 2)


class WindowsCodePageTest(unittest.TestCase):
    """A legacy console code page (cp949 on Korean Windows) must not stop the output."""

    def test_prints_emoji_under_cp949(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "input.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('ERROR: demo-1.0-r0 do_compile: oe_runmake failed \U0001f680\n| main.c:3:10: fatal error: demo.h: No such file or directory\n')
            env = dict(os.environ, PYTHONIOENCODING="cp949")
            for extra in ([], ["--json"]):
                cmd = [sys.executable, SCRIPT] + ['--no-follow'] + extra + [path]
                proc = subprocess.run(cmd, capture_output=True, env=env)
                self.assertNotIn(b"UnicodeEncodeError", proc.stderr)
                self.assertIn(proc.returncode, (0, 1))
                if not extra:
                    self.assertIn("\U0001f680".encode("utf-8"), proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
