"""Unit tests for skills/selinux-avc-explain/scripts/te_check.py.

Run from the repository root:  python3 -I plugins/selinux-tools/tests/test_te_check.py
checkmodule tests run only where checkmodule is installed; seinfo is replaced by a stand-in script.
"""
import io
import os
import shutil
import stat
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_DIR = os.path.join(HERE, "..", "skills", "selinux-avc-explain", "scripts")
sys.path.insert(0, SCRIPT_DIR)

import te_check  # noqa: E402

MODULE_OK = textwrap.dedent("""\
    module netcfg_fix 1.0;

    require {
        type netcfgd_t;
        class netlink_route_socket { nlmsg_write };
    }

    allow netcfgd_t self:netlink_route_socket nlmsg_write;
""")

MODULE_TYPO = MODULE_OK.replace("netlink_route_socket nlmsg_write;", "netlink_route_socket nlmsg_writ;")


class Parsing(unittest.TestCase):
    def test_uses_reads_sets_self_and_transitions(self):
        types, classes = te_check.uses(textwrap.dedent("""\
            allow netcfgd_t self:netlink_route_socket { create nlmsg_write };
            allow netcfgd_t { var_lib_t var_run_t }:file { read write };
            type_transition netcfgd_t dnsmasq_exec_t:process dnsmasq_t;
        """))
        self.assertEqual(types, {"netcfgd_t", "var_lib_t", "var_run_t", "dnsmasq_exec_t", "dnsmasq_t"})
        self.assertEqual(classes["netlink_route_socket"], {"create", "nlmsg_write"})
        self.assertEqual(classes["file"], {"read", "write"})
        self.assertIn("process", classes)

    def test_required_reads_require_block(self):
        types, classes = te_check.required(MODULE_OK)
        self.assertEqual(types, {"netcfgd_t"})
        self.assertEqual(classes, {"netlink_route_socket": {"nlmsg_write"}})

    def test_wrap_bare_rules(self):
        out = te_check.wrap_bare_rules("allow netcfgd_t var_lib_t:file write;")
        self.assertIn("module te_check 1.0;", out)
        self.assertIn("\ttype netcfgd_t;", out)
        self.assertIn("\tclass file { write };", out)
        self.assertTrue(out.rstrip().endswith("allow netcfgd_t var_lib_t:file write;"))

    def test_interfaces_skip_keywords(self):
        text = "policy_module(netcfgd, 1.0)\ndnsmasq_domtrans(netcfgd_t)\nfiles_read_etc_files(netcfgd_t)\n"
        self.assertEqual(te_check.interfaces(text), ["dnsmasq_domtrans", "files_read_etc_files"])


class ExitCode(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(te_check.exit_code([{"status": "passed"}, {"status": "skipped"}]), 0)
        self.assertEqual(te_check.exit_code([{"status": "passed"}, {"status": "failed"}]), 1)
        self.assertEqual(te_check.exit_code([{"status": "skipped"}, {"status": "skipped"}]), 3)


@unittest.skipUnless(shutil.which("checkmodule"), "checkmodule not installed")
class Compile(unittest.TestCase):
    def test_module_passes(self):
        results, _ = te_check.check(MODULE_OK)
        self.assertEqual(results[0]["status"], "passed")

    def test_permission_typo_fails(self):
        results, _ = te_check.check(MODULE_TYPO)
        self.assertEqual(results[0]["status"], "failed")
        self.assertIn("nlmsg_writ", results[0]["detail"])

    def test_bare_rules_note(self):
        results, notes = te_check.check("allow netcfgd_t var_lib_t:file write;")
        self.assertEqual(results[0]["status"], "passed")
        self.assertTrue(any("only syntax" in n for n in notes))


class Names(unittest.TestCase):
    """seinfo is a stand-in that knows netcfgd_t and netlink_route_socket { create nlmsg_write }."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        stub = os.path.join(self.tmp, "seinfo")
        with open(stub, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent("""\
                #!/bin/sh
                # seinfo POLICY -t TYPE | -c CLASS -x
                case "$2" in
                  -t) [ "$3" = netcfgd_t ] && { echo "Types: 1"; echo "   netcfgd_t"; exit 0; }; echo "Types: 0"; exit 0;;
                  -c) [ "$3" = netlink_route_socket ] && { echo "Classes: 1"; echo "   class netlink_route_socket"; echo "{"; echo "   create"; echo "   nlmsg_write"; echo "}"; exit 0; }; echo "Classes: 0"; exit 0;;
                esac
                exit 1
            """))
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IXUSR)
        self.env = mock.patch.dict(os.environ, {"PATH": self.tmp + os.pathsep + os.environ.get("PATH", "")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp)

    def test_known_names_pass(self):
        r = te_check.check_names(MODULE_OK, "/fake/policy.33")
        self.assertEqual(r["status"], "passed")

    def test_unknown_type_and_permission_fail(self):
        text = "allow netcfg_t self:netlink_route_socket nlmsg_writ;"
        r = te_check.check_names(text, "/fake/policy.33")
        self.assertEqual(r["status"], "failed")
        self.assertIn("type netcfg_t", r["detail"])
        self.assertIn("permission netlink_route_socket:nlmsg_writ", r["detail"])

    def test_no_policy_is_skipped(self):
        self.assertEqual(te_check.check_names(MODULE_OK, None)["status"], "skipped")


class Cli(unittest.TestCase):
    def test_no_tools_exit_3(self):
        with tempfile.TemporaryDirectory() as empty, \
                mock.patch.dict(os.environ, {"PATH": empty}), \
                mock.patch.object(te_check, "RUNNING_POLICY", "/nonexistent"), \
                tempfile.NamedTemporaryFile("w", suffix=".te", delete=False, encoding="utf-8") as f:
            f.write(MODULE_OK)
            f.flush()
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = te_check.main([f.name])
        os.unlink(f.name)
        self.assertEqual(code, 3)
        self.assertIn("checkmodule not found", buf.getvalue())
        self.assertIn("not compiled", buf.getvalue())

    def test_interface_calls_without_headers_are_skipped(self):
        with mock.patch.object(te_check, "DEVEL_MAKEFILE", "/nonexistent/Makefile"):
            results, _ = te_check.check("policy_module(netcfgd, 1.0)\ndnsmasq_domtrans(netcfgd_t)\n")
        self.assertEqual(results[0]["check"], "interfaces")
        self.assertEqual(results[0]["status"], "skipped")
        self.assertIn("dnsmasq_domtrans", results[0]["detail"])


if __name__ == "__main__":
    unittest.main()
