"""Unit tests for .github/scripts/log_compare.py. No Claude and no network.

Run from the repository root:  python3 -I .github/scripts/tests/test_log_compare.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.dirname(HERE))

import log_compare as lc  # noqa: E402

CASES = {c["id"]: c for c in lc.load_cases()}


def row(arm, score, cost, case="a", repeat=1, plugin="yocto-tools"):
    return {"case": case, "plugin": plugin, "real": True, "arm": arm, "repeat": repeat, "score": score, "note": "",
            "script": arm == "on", "outside": False, "tools": 3, "cost": cost, "turns": 4, "tokens": 1000, "end": "success"}


class CasesTest(unittest.TestCase):
    def test_four_cases_per_plugin_and_no_hint_at_the_plugin(self):
        for plugin in lc.PLUGINS:
            self.assertEqual(sum(c["plugin"] == plugin for c in CASES.values()), 4)
        for c in CASES.values():
            self.assertNotRegex(c["request"], r"avc_parse|bb_log_scan|plugin|skill|parser")
            self.assertIn(c["file"], ("audit.log", "build.log"))

    def test_real_logs_are_pinned(self):
        for c in CASES.values():
            if "generated" not in c["log"]:
                self.assertRegex(c["log"]["sha256"], r"^[0-9a-f]{64}$")
                self.assertIn(c["log"]["source"], lc.SOURCES)


class MadeLogsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.logs = cls.dir.name
        make = os.path.join(ROOT, "plugins", "selinux-tools", "compare", "make_logs.py")
        subprocess.run([sys.executable, "-I", make, cls.logs], check=True, capture_output=True)
        for c in CASES.values():
            if "generated" in c["log"]:
                os.replace(os.path.join(cls.logs, c["log"]["generated"]), lc.log_path(cls.logs, c))

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_sizes_and_causes(self):
        with open(lc.log_path(self.logs, CASES["s3-boot-causes"]), encoding="utf-8") as f:
            text = f.read()
        self.assertGreater(text.count("\n"), 4000)
        self.assertEqual(text.count("GetBearer"), 1)
        self.assertNotIn("/var/lib/netcfgd/lease state", text)  # only hex-encoded
        self.assertEqual(lc.denials(lc.log_path(self.logs, CASES["s3-boot-causes"]), "netcfgd_t"), {
            ("netcfgd_t", "netlink_route_socket", "nlmsg_write"), ("dns_port_t", "udp_socket", "name_bind"),
            ("var_lib_t", "file", "write"), ("modemd_t", "dbus", "send_msg")})

    def test_paths_grading(self):
        c = CASES["s4-relabel-paths"]
        good = lc.sample(c, self.logs, False)
        self.assertEqual(lc.grade(c, good, self.logs)[0], 1.0)
        self.assertAlmostEqual(lc.grade(c, good + "\n/var/log/netcfgd.log", self.logs)[0], 0.9)
        self.assertEqual(lc.grade(c, "", self.logs), (0.0, "no answer"))


class GradeTest(unittest.TestCase):
    def test_sample_answers(self):
        for c in CASES.values():
            if "good" in c:
                self.assertEqual(lc.grade(c, c["good"], "")[0], 1.0, c["id"])
                self.assertLess(lc.grade(c, c["wrong"], "")[0], 0.5, c["id"])

    def test_both_korean_words_for_a_domain_transition(self):
        dnsmasq = CASES["s3-boot-causes"]["grade"]["expect"][1]
        self.assertEqual(lc.match_line(dnsmasq, "dnsmasq 53 bind | 전용 도메인으로 전이하지 않음 | 도메인 전이 추가"), "right")
        self.assertEqual(lc.match_line(dnsmasq, "dnsmasq 53 bind | 포트 권한 없음 | allow 추가"), "about")

    def test_task_rows(self):
        c = CASES["y1-four-recipes"]
        table = ("recipe\ttask\t근본 원인\n"
                 "libdnf-native-0.66.0-r0\tdo_compile\tstd::int64_t 없음\n"
                 "firefox\tdo_compile\tstyle crate 오류\n"
                 "gcc\tdo_compile\t오류\n")
        score, note = lc.grade(c, table, "")
        self.assertAlmostEqual(score, 1 / 5)     # one right, one about a real failure, one invented recipe
        self.assertIn("extra: gcc", note)
        self.assertEqual(lc.match_task(c["grade"]["expect"][0], "libdnf | compile | <cstdint> 빠짐"), "right")

    def test_denial_lines(self):
        truth = {("proc_t", "file", "write"), ("rhgb_t", "capability", "chown")}
        self.assertEqual(lc.grade_denials("proc_t file write\nself capability { chown }\n", truth)[0], 1.0)
        self.assertEqual(lc.grade_denials("proc_t file write read\n", truth)[0], 1 / 3)

    def test_allow_rules(self):
        te = "# allow a_t x_t:file read;\nallow a_t { x_t self }:{ file dir } { read write };\nallow b_t x_t:file read;\n"
        got = lc.allowed(te, "a_t")
        self.assertEqual(len(got), 8)
        self.assertIn(("a_t", "dir", "write"), got)


class TraceTest(unittest.TestCase):
    def test_trace_and_flags(self):
        lines = [json.dumps({"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "name": "Bash", "input": {"command": "python3 /x/avc_parse.py audit.log"}}]}}),
                 "not json",
                 json.dumps({"type": "result", "subtype": "success", "total_cost_usd": 0.12, "num_turns": 3, "result": "done",
                             "modelUsage": {"m": {"inputTokens": 10, "outputTokens": 5, "cacheReadInputTokens": 85}}})]
        t = lc.read_trace(lines)
        self.assertEqual((t["cost"], t["turns"], t["tokens"], t["text"], t["end"]), (0.12, 3, 100, "done", "success"))
        self.assertEqual(lc.what_ran(t["calls"])[:2], (True, False))
        self.assertTrue(lc.what_ran([("Bash", {"command": "cat /r/plugins/x/compare/cases.json"})])[1])

    def test_plan_alternates_and_covers(self):
        cases = list(CASES.values())
        runs = list(lc.plan(cases, 1, 2))
        self.assertEqual(len(runs), 32)
        self.assertEqual({a for _, a, _ in runs[::2]}, {"on", "off"})

    def test_arms(self):
        c = CASES["y1-four-recipes"]
        self.assertNotIn("--plugin-dir", lc.command(c, "off"))
        self.assertTrue(lc.command(c, "on")[-1].endswith("yocto-tools"))


class VerdictTest(unittest.TestCase):
    def rows(self, on, off, on_cost=0.1, off_cost=0.1):
        out = []
        for n, (a, b) in enumerate(zip(on, off)):
            for repeat in (1, 2):
                out += [row("on", a, on_cost, "c%d" % n, repeat), row("off", b, off_cost, "c%d" % n, repeat)]
        return out

    def test_words(self):
        word = lambda *a, **k: lc.verdict(self.rows(*a, **k))[0]
        self.assertEqual(word([1, 1, 1, 1], [0.7, 0.7, 1, 1]), "keep")
        self.assertEqual(word([1, 1, 1, 1], [0.3, 1, 1, 1]), "retire")          # one case only, no saving
        self.assertEqual(word([1, 1], [1, 1], off_cost=0.13), "keep")
        self.assertEqual(word([1, 1], [1, 1], off_cost=0.113), "measure again")
        self.assertEqual(word([1, 1], [0.93, 0.93]), "measure again")
        self.assertEqual(word([1, 1], [1, 1], on_cost=0.13), "retire")
        self.assertEqual(word([0.8, 0.8], [1, 1], off_cost=0.2), "retire")

    def test_report(self):
        text = lc.report(self.rows([1, 1], [1, 0.5]))
        self.assertIn("| c0 | real | 1.00 1.00 / 1.00 1.00 |", text)
        self.assertIn("yocto-tools: **", text)


if __name__ == "__main__":
    unittest.main()
