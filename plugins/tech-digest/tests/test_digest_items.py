"""Unit tests for skills/tech-digest/scripts/digest_items.py.

Run from the repository root:  python3 -I plugins/tech-digest/tests/test_digest_items.py
All items below are made up; links point at example.org.
"""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "skills", "tech-digest", "scripts", "digest_items.py")
sys.path.insert(0, os.path.dirname(SCRIPT))

import digest_items as di  # noqa: E402

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 14, 0, 0, tzinfo=UTC)

DAILY_LIST = """\
1. net-next is closed for the merge window; only fixes go to net until it reopens. https://example.org/netdev/net-next-closed
2. iproute2: `ip route show` now prints routes sorted by metric by default. https://example.org/iproute2/route-show-order
3. Claude Code: plugin hooks get a new `session_source` field. https://example.org/claude-code/hooks-session-source
4. libnl: new helper to read the link's permanent address. https://example.org/libnl/permaddr-helper
5. ci-bot: Build #4521 passed on main. https://example.org/ci/build-4521
6. Merge branch 'misc-cleanups' (no description). https://example.org/git/merge-misc-cleanups
"""

KDIST = """\
<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>The Linux Kernel Archives</title>
<item><title>6.13: mainline</title><link>https://example.org/kernel/6.13</link>
  <pubDate>Sun, 13 Dec 2026 22:10:00 +0000</pubDate></item>
<item><title>6.12.4: stable</title><link>https://example.org/kernel/6.12.4</link>
  <pubDate>Thu, 10 Dec 2026 12:00:00 +0000</pubDate></item>
<item><title>6.12.1: stable</title><link>https://example.org/kernel/6.12.1</link>
  <pubDate>Mon, 30 Nov 2026 12:00:00 +0000</pubDate></item>
</channel></rss>
"""

ATOM = """\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Release notes from claude-code</title>
<entry><title>v9.1.0</title><link rel="alternate" href="https://example.org/claude-code/v9.1.0"/>
  <updated>2026-12-09T18:00:00Z</updated>
  <content type="html">&lt;p&gt;Breaking: plugin hooks no longer receive the legacy field.&lt;/p&gt;</content></entry>
<entry><title>v9.0.2</title><link rel="alternate" href="https://example.org/claude-code/v9.0.2"/>
  <updated>2026-12-08T18:00:00Z</updated><content>Fix a typo in /help.</content></entry>
<entry><title>v9.0.0</title><link rel="alternate" href="https://example.org/claude-code/v9.0.0"/>
  <updated>2026-12-01T18:00:00Z</updated><content>Older release.</content></entry>
</feed>
"""


def titles(items):
    return [i["title"] for i in items]


class ParseText(unittest.TestCase):
    def test_numbered_list(self):
        items = di.parse_text(DAILY_LIST, "paste")
        self.assertEqual(len(items), 6)
        self.assertEqual(items[1]["url"], "https://example.org/iproute2/route-show-order")
        self.assertNotIn("https://", items[1]["title"])

    def test_title_then_link_on_next_line(self):
        items = di.parse_text("libnl 3.12 released\nhttps://example.org/libnl/3.12\n", "paste")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://example.org/libnl/3.12")

    def test_blank_line_separates_messages(self):
        text = "alice: systemd 260 is out https://example.org/systemd/260\n\nbob: SELinux refpolicy update\n"
        items = di.parse_text(text, "slack")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[1]["url"], "")

    def test_date_in_text(self):
        items = di.parse_text("- 2026-12-01 iproute2 6.18 tagged https://example.org/iproute2/6.18\n", "paste")
        self.assertEqual(items[0]["date"].date(), dt.date(2026, 12, 1))


class ParseXml(unittest.TestCase):
    def test_rss(self):
        items = di.parse_any(KDIST, "kdist.xml")
        self.assertEqual(titles(items), ["6.13: mainline", "6.12.4: stable", "6.12.1: stable"])
        self.assertEqual(items[0]["date"], dt.datetime(2026, 12, 13, 22, 10, tzinfo=UTC))
        self.assertEqual(items[0]["source"], "The Linux Kernel Archives")

    def test_atom(self):
        items = di.parse_any(ATOM, "cc.atom")
        self.assertEqual(items[0]["url"], "https://example.org/claude-code/v9.1.0")
        self.assertIn("no longer receive", items[0]["text"])
        self.assertNotIn("<p>", items[0]["text"])

    def test_bad_xml_is_reported_not_raised(self):
        res = di.build([("broken.xml", "<rss><channel><item>")], now=NOW)
        self.assertEqual(res["parsed"], 0)
        self.assertEqual(len(res["errors"]), 1)


class Classify(unittest.TestCase):
    def setUp(self):
        self.res = di.build([("paste", DAILY_LIST)], now=NOW)

    def test_noise_dropped(self):
        reasons = sorted(i["drop"] for i in self.res["dropped"])
        self.assertEqual(reasons, ["ci-bot", "empty-merge"])

    def test_breaking_first(self):
        first = self.res["items"][0]
        self.assertTrue(first["breaking"])
        self.assertIn(first["topic"], ("net-next", "iproute2"))

    def test_topics(self):
        by_url = {i["url"].rsplit("/", 1)[-1]: i["topic"] for i in self.res["items"]}
        self.assertEqual(by_url["permaddr-helper"], "netlink")
        self.assertEqual(by_url["hooks-session-source"], "claude-code")
        self.assertEqual(by_url["route-show-order"], "iproute2")

    def test_work_focus_topics(self):
        text = (
            "1. rmnet: add a QMAP v5 checksum offload fix. https://example.org/netdev/rmnet-qmap\n"
            "2. clatd: move 464xlat translation to an eBPF program. https://example.org/android/clatd-bpf\n"
            "3. nftables 1.2.0: new `nft list hooks` output. https://example.org/netfilter/nftables-1.2.0\n"
            "4. iptables-nft: fix rule ordering with ip6tables. https://example.org/netfilter/iptables-order\n"
            "5. libbpf v1.7.0: new tc attach API. https://example.org/bpf/libbpf-1.7.0\n"
            "6. A2A v0.4.0: agent cards gain signed skills. https://example.org/a2a/v0.4.0\n"
            "7. modelcontextprotocol: new spec release with tasks. https://example.org/mcp/spec-tasks\n"
        )
        res = di.build([("paste", text)], now=NOW)
        by_url = {i["url"].rsplit("/", 1)[-1]: i["topic"] for i in res["items"]}
        self.assertEqual(by_url["rmnet-qmap"], "mobile-datapath")
        # clat wins over eBPF: the mobile datapath is the more specific topic.
        self.assertEqual(by_url["clatd-bpf"], "mobile-datapath")
        self.assertEqual(by_url["nftables-1.2.0"], "netfilter")
        self.assertEqual(by_url["iptables-order"], "netfilter")
        self.assertEqual(by_url["libbpf-1.7.0"], "ebpf")
        # "skills" alone would tag claude-code; A2A comes first.
        self.assertEqual(by_url["v0.4.0"], "ai-agents")
        self.assertEqual(by_url["spec-tasks"], "ai-agents")

    def test_merge_with_description_is_kept(self):
        text = ("1. Merge branch 'rtnl-fixes': fix a use-after-free in rtnetlink when a link is deleted "
                "during a dump https://example.org/net/rtnl-fixes\n")
        res = di.build([("paste", text)], now=NOW)
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["items"][0]["topic"], "netlink")

    def test_dependabot_dropped(self):
        res = di.build([("paste", "1. dependabot[bot]: Bump actions/checkout from 3 to 4\n")], now=NOW)
        self.assertEqual(res["dropped"][0]["drop"], "bot")


class Window(unittest.TestCase):
    def test_weekly_window_from_until(self):
        res = di.build([("kdist.xml", KDIST), ("cc.atom", ATOM)], period="weekly",
                       until=di.day_arg("2026-12-13", end_of_day=True), now=NOW)
        kept = titles(res["items"])
        self.assertIn("6.13: mainline", kept)
        self.assertIn("6.12.4: stable", kept)
        self.assertNotIn("6.12.1: stable", kept)
        self.assertEqual(sorted(titles(res["outside_window"])), ["6.12.1: stable", "v9.0.0"])
        self.assertEqual(res["window"], ["2026-12-06", "2026-12-13"])
        self.assertEqual(res["iso_week"], "2026-W50")

    def test_explicit_since(self):
        res = di.build([("kdist.xml", KDIST)], since=di.day_arg("2026-11-01"),
                       until=di.day_arg("2026-12-31", end_of_day=True), now=NOW)
        self.assertEqual(len(res["items"]), 3)

    def test_undated_items_always_kept(self):
        res = di.build([("paste", DAILY_LIST)], period="daily", now=NOW)
        self.assertEqual(len(res["items"]), 4)
        self.assertEqual(res["outside_window"], [])

    def test_feed_name_gives_topic(self):
        res = di.build([("cc.atom", ATOM)], period="weekly", until=di.day_arg("2026-12-13", True), now=NOW)
        topics = {i["title"]: i["topic"] for i in res["items"]}
        self.assertEqual(topics["v9.0.2"], "claude-code")
        self.assertTrue(next(i for i in res["items"] if i["title"] == "v9.1.0")["breaking"])


class Dedupe(unittest.TestCase):
    def test_same_link(self):
        text = ("1. libnl 3.12 released https://example.org/libnl/3.12\n"
                "2. New libnl release 3.12 is out https://example.org/libnl/3.12/\n")
        res = di.build([("paste", text)], now=NOW)
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(len(res["items"][0]["also"]), 1)

    def test_same_release_from_two_sources(self):
        text = "1. Linux 6.13 released https://example.org/lkml/6.13-announce\n"
        res = di.build([("kdist.xml", KDIST), ("paste", text)], period="weekly",
                       until=di.day_arg("2026-12-13", True), now=NOW)
        k613 = [i for i in res["items"] if i["version"] == "6.13"]
        self.assertEqual(len(k613), 1)
        self.assertIn("https://example.org/lkml/6.13-announce", k613[0]["also"])


class Cli(unittest.TestCase):
    def run_cli(self, args, stdin=""):
        return subprocess.run([sys.executable, "-I", SCRIPT] + args, input=stdin, capture_output=True,
                              text=True, timeout=60)

    def test_stdin_text(self):
        r = self.run_cli(["-"], DAILY_LIST)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DROPPED", r.stdout)
        self.assertNotIn("4521", r.stdout.split("DROPPED")[0])

    def test_json_and_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "kdist.xml")
            with open(p, "w", encoding="utf-8") as f:
                f.write(KDIST)
            r = self.run_cli(["--period", "weekly", "--until", "2026-12-13", "--json", p])
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual([i["date"] for i in data["items"]], ["2026-12-13", "2026-12-10"])

    def test_nothing_found(self):
        r = self.run_cli(["-"], "")
        self.assertEqual(r.returncode, 1)

    def test_fetch_refuses_plain_http(self):
        r = self.run_cli(["--fetch", "http://example.org/feed.xml"])
        self.assertEqual(r.returncode, 2)
        self.assertIn("only https", r.stderr)

    def test_bad_date(self):
        r = self.run_cli(["--until", "13/12/2026", "-"], "x")
        self.assertEqual(r.returncode, 2)


class WindowsCodePageTest(unittest.TestCase):
    """A legacy console code page (cp949 on Korean Windows) must not stop the output."""

    def test_prints_emoji_under_cp949(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "input.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('1. \U0001f680 demo release notes https://example.org/demo/release\n')
            env = dict(os.environ, PYTHONIOENCODING="cp949")
            for extra in ([], ["--json"]):
                cmd = [sys.executable, SCRIPT] + ['--period', 'daily'] + extra + [path]
                proc = subprocess.run(cmd, capture_output=True, env=env)
                self.assertNotIn(b"UnicodeEncodeError", proc.stderr)
                self.assertIn(proc.returncode, (0, 1))
                if not extra:
                    self.assertIn("\U0001f680".encode("utf-8"), proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
