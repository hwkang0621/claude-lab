"""Unit tests for skills/selinux-avc-explain/scripts/avc_parse.py.

Run from the repository root:  python3 -I plugins/selinux-tools/tests/test_avc_parse.py
All log lines below are synthetic.
"""
import io
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "skills", "selinux-avc-explain", "scripts", "avc_parse.py")
sys.path.insert(0, os.path.dirname(SCRIPT))

import avc_parse  # noqa: E402

AUDIT_EVENT = """\
type=AVC msg=audit(1765700000.101:812): avc:  denied  { read } for  pid=4242 comm="netcfgd" name="netcfgd.conf" dev="mmcblk0p2" ino=1312 scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:default_t:s0 tclass=file permissive=0
type=SYSCALL msg=audit(1765700000.101:812): arch=c00000b7 syscall=56 success=no exit=-13 a0=ffffff9c a1=55a0 a2=0 a3=0 items=1 ppid=1 pid=4242 auid=4294967295 uid=0 gid=0 comm="netcfgd" exe="/usr/sbin/netcfgd" subj=system_u:system_r:netcfgd_t:s0 key=(null)
type=CWD msg=audit(1765700000.101:812): cwd="/"
type=PATH msg=audit(1765700000.101:812): item=0 name="/opt/netcfg/etc/netcfgd.conf" inode=1312 dev=b3:02 mode=0100644 ouid=0 ogid=0 rdev=00:00 obj=system_u:object_r:default_t:s0 nametype=NORMAL
type=AVC msg=audit(1765700005.330:815): avc:  denied  { read } for  pid=4242 comm="netcfgd" name="netcfgd.conf" dev="mmcblk0p2" ino=1312 scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:default_t:s0 tclass=file permissive=0
type=AVC msg=audit(1765700005.331:816): avc:  denied  { open } for  pid=4242 comm="netcfgd" path="/opt/netcfg/etc/netcfgd.conf" dev="mmcblk0p2" ino=1312 scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:default_t:s0 tclass=file permissive=0
"""

DMESG = (
    "[   12.402113] audit: type=1400 audit(1765700100.250:90): avc:  denied  { name_connect } for  "
    'pid=901 comm="httpd" dest=5432 scontext=system_u:system_r:httpd_t:s0 '
    "tcontext=system_u:object_r:postgresql_port_t:s0 tclass=tcp_socket permissive=1\n"
)

JOURNAL_USER_AVC = (
    "Dec 14 10:00:01 board dbus-daemon[311]: [system] "
    "type=USER_AVC msg=audit(1765700200.010:77): pid=311 uid=81 auid=4294967295 ses=4294967295 "
    "subj=system_u:system_r:system_dbusd_t:s0 msg='avc:  denied  { send_msg } for msgtype=method_call "
    "interface=org.example.NetCfg1 member=GetLinks dest=org.example.NetCfg spid=1500 tpid=4242 "
    "scontext=system_u:system_r:dbustest_t:s0 tcontext=system_u:system_r:netcfgd_t:s0 tclass=dbus "
    "permissive=0 exe=\"/usr/bin/dbus-daemon\" sauid=81 hostname=? addr=? terminal=?'\n"
)

INTERPRETED = """\
----
type=PROCTITLE msg=audit(12/14/2026 10:15:02.123:456) : proctitle=/usr/sbin/netcfgd
type=SYSCALL msg=audit(12/14/2026 10:15:02.123:456) : arch=aarch64 syscall=execve success=no exit=EACCES(Permission denied) comm=netcfgd exe=/usr/sbin/netcfgd subj=system_u:system_r:initrc_t:s0 key=(null)
type=AVC msg=audit(12/14/2026 10:15:02.123:456) : avc:  denied  { execmem } for  pid=4300 comm=netcfgd scontext=system_u:system_r:initrc_t:s0 tcontext=system_u:system_r:initrc_t:s0 tclass=process permissive=0
"""

ANDROID_STYLE = (
    "avc: denied { search } for name=\"net\" dev=\"proc\" ino=4026531 "
    "scontext=u:r:testapp_t:s0:c12,c257 tcontext=u:object_r:proc_net_t:s0 tclass=dir permissive=0\n"
)

HEX_NAME = (
    "type=AVC msg=audit(1765700300.000:99): avc:  denied  { getattr } for  pid=7 comm=\"sh\" "
    "path=2F746D702F6D7920646972 dev=\"tmpfs\" ino=5 "
    "scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:tmp_t:s0 tclass=dir permissive=0\n"
)

GRANTED = (
    "type=AVC msg=audit(1765700400.000:120): avc:  granted  { setenforce } for  pid=1 comm=\"load_policy\" "
    "scontext=system_u:system_r:load_policy_t:s0 tcontext=system_u:object_r:security_t:s0 tclass=security\n"
)


def parse(text):
    return avc_parse.analyze(io.StringIO(text))


class ParseTests(unittest.TestCase):
    def test_dedup_and_join(self):
        r = parse(AUDIT_EVENT)
        self.assertEqual(r["events"], 3)
        self.assertEqual(len(r["denials"]), 2)  # {read} x2, {open} x1
        read = next(d for d in r["denials"] if d["perms"] == ["read"])
        self.assertEqual(read["count"], 2)
        self.assertEqual(read["stype"], "netcfgd_t")
        self.assertEqual(read["ttype"], "default_t")
        self.assertEqual(read["tclass"], "file")
        self.assertIs(read["permissive"], False)
        self.assertIn("/usr/sbin/netcfgd", read["exe"])
        self.assertIn("/opt/netcfg/etc/netcfgd.conf", read["paths"])
        self.assertIn("generic-target-label", read["hints"])
        # rules roll up perms per (source, target, class)
        self.assertEqual(r["naive_rules"], ["allow netcfgd_t default_t:file { open read };"])

    def test_dmesg_permissive_port(self):
        r = parse(DMESG)
        d = r["denials"][0]
        self.assertEqual(d["tclass"], "tcp_socket")
        self.assertIs(d["permissive"], True)
        self.assertIn("permissive", d["hints"])
        self.assertIn("port-label-or-boolean", d["hints"])
        self.assertEqual(d["extra"].get("dest"), ["5432"])

    def test_user_avc_dbus(self):
        r = parse(JOURNAL_USER_AVC)
        d = r["denials"][0]
        self.assertEqual(d["source"], "USER_AVC")
        self.assertEqual((d["stype"], d["ttype"], d["tclass"]), ("dbustest_t", "netcfgd_t", "dbus"))
        self.assertEqual(d["perms"], ["send_msg"])
        self.assertTrue(any("org.example.NetCfg1.GetLinks" in x for x in d["dbus"]), d["dbus"])
        self.assertIn("dbus", d["hints"])
        self.assertIs(d["permissive"], False)

    def test_interpreted_ausearch(self):
        r = parse(INTERPRETED)
        d = r["denials"][0]
        self.assertEqual(d["perms"], ["execmem"])
        self.assertEqual(d["comms"], ["netcfgd"])
        self.assertIn("/usr/sbin/netcfgd", d["exe"])
        self.assertIn("dangerous-perm", d["hints"])
        self.assertIn("generic-source-domain", d["hints"])
        self.assertEqual(d["first_seen"], "12/14/2026 10:15:02.123")

    def test_android_style_and_mcs(self):
        r = parse(ANDROID_STYLE)
        d = r["denials"][0]
        self.assertEqual(d["stype"], "testapp_t")
        self.assertEqual(d["ttype"], "proc_net_t")
        self.assertIn("mls-level-differs", d["hints"])

    def test_hex_path_decoded(self):
        r = parse(HEX_NAME)
        self.assertIn("/tmp/my dir", r["denials"][0]["paths"])

    def test_granted_kept_apart(self):
        r = parse(GRANTED + AUDIT_EVENT)
        self.assertEqual(len(r["granted"]), 1)
        self.assertTrue(all("setenforce" not in rule for rule in r["naive_rules"]))

    def test_noise_lines_ignored(self):
        r = parse("hello\nkernel: eth0 link up\n----\n")
        self.assertEqual(r["events"], 0)
        self.assertEqual(r["denials"], [])

    def test_malformed_avc_counted(self):
        r = parse("type=AVC msg=audit(1.0:1): avc:  denied  { read } for  pid=1\n")
        self.assertEqual(r["unparsed_avc_lines"], 1)


def big_log(noisy=300):
    """One noisy domain with many different targets, and one rare denial of another domain at the end."""
    line = ('type=AVC msg=audit(1765700000.%03d:%d): avc:  denied  { %s } for  pid=9 comm="%s" name="%s" dev="sda" '
            "ino=1 scontext=system_u:system_r:%s:s0 tcontext=system_u:object_r:%s:s0 tclass=file permissive=0\n")
    out = [line % (n % 1000, n, "read", "scanner", "f%d" % n, "scanner_t", "type%d_t" % n) for n in range(noisy)]
    out += [line % (0, 9000 + n, "write", "netcfgd", "lease%d" % n, "netcfgd_t", "var_lib_t") for n in range(12)]
    out.append(line % (0, 9100, "unlink", "netcfgd", "lease0", "netcfgd_t", "var_lib_t"))
    return "".join(out)


class BigLogTests(unittest.TestCase):
    def cli(self, *args, text=None):
        return subprocess.run([sys.executable, "-I", SCRIPT, *args], input=text or big_log(),
                              capture_output=True, text=True, check=False)

    def test_summary_is_short_and_keeps_the_rare_domain(self):
        out = self.cli(text=big_log(2000)).stdout
        self.assertLess(len(out), 26000)
        self.assertIn("netcfgd_t: 13 event(s), 1 row(s)", out)
        self.assertIn("x13 -> var_lib_t : file { unlink write }", out)
        self.assertIn("(+11 more)", out)
        self.assertIn("scanner_t: 2000 event(s), 2000 row(s)  (rows not shown: --source scanner_t)", out)

    def test_filter_shows_every_name_and_only_its_rules(self):
        out = self.cli("--source", "netcfgd_t").stdout
        for n in range(12):
            self.assertIn("lease%d" % n, out)
        self.assertIn("allow netcfgd_t var_lib_t:file { unlink write };", out)
        self.assertNotIn("scanner_t", out)

    def test_filtered_but_still_big_is_a_summary_with_rules(self):
        out = self.cli("--source", "scanner_t").stdout
        self.assertIn("summarized", out)
        self.assertIn("allow scanner_t type7_t:file read;", out)

    def test_details_and_no_match(self):
        self.assertIn("[300] denied", self.cli("--details").stdout)
        p = self.cli("--source", "nosuch_t")
        self.assertEqual(p.returncode, 1)
        self.assertIn("netcfgd_t, scanner_t", p.stdout)


class CliTests(unittest.TestCase):
    def run_cli(self, args, stdin):
        return subprocess.run(
            [sys.executable, "-I", SCRIPT] + args,
            input=stdin, capture_output=True, text=True, check=False,
        )

    def test_text_output(self):
        p = self.run_cli([], AUDIT_EVENT + JOURNAL_USER_AVC)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("netcfgd_t -> default_t : file", p.stdout)
        self.assertIn("allow dbustest_t netcfgd_t:dbus send_msg;", p.stdout)

    def test_json_output(self):
        p = self.run_cli(["--json"], DMESG)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["denials"][0]["ttype"], "postgresql_port_t")

    def test_no_avc_exit_1(self):
        p = self.run_cli([], "nothing here\n")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no AVC", p.stdout)

    def test_missing_file_exit_2(self):
        p = self.run_cli(["/nonexistent/audit.log"], "")
        self.assertEqual(p.returncode, 2)


class WindowsCodePageTest(unittest.TestCase):
    """A legacy console code page (cp949 on Korean Windows) must not stop the output."""

    def test_prints_emoji_under_cp949(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "input.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('type=AVC msg=audit(1734567890.123:456): avc:  denied  { write } for  pid=900 comm="demo" name="\U0001f680.sock" dev="tmpfs" ino=1 scontext=system_u:system_r:demo_t:s0 tcontext=system_u:object_r:var_run_t:s0 tclass=sock_file permissive=0\n')
            env = dict(os.environ, PYTHONIOENCODING="cp949")
            for extra in ([], ["--json"]):
                cmd = [sys.executable, SCRIPT] + [] + extra + [path]
                proc = subprocess.run(cmd, capture_output=True, env=env)
                self.assertNotIn(b"UnicodeEncodeError", proc.stderr)
                self.assertIn(proc.returncode, (0, 1))
                if not extra:
                    self.assertIn("\U0001f680".encode("utf-8"), proc.stdout)


if __name__ == "__main__":
    unittest.main()
