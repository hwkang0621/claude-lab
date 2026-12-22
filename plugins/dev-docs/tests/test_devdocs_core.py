"""Unit tests for the dev-docs search core (standard library only).

Run from the repository root:  python3 -I plugins/dev-docs/tests/test_devdocs_core.py
Fixtures in tests/fixtures/ are short fake documents written for these tests.
"""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "..", "server")
FIXTURES = os.path.join(HERE, "fixtures")
FIXTURE_CONFIG = os.path.join(FIXTURES, "dev-docs.toml")
FIXTURE_QUERIES = os.path.join(HERE, "..", "evals", "retrieval", "fixture-queries.jsonl")
sys.path.insert(0, SERVER)

from devdocs import bm25, config, sources, store  # noqa: E402
from devdocs.evaluate import evaluate, load_queries  # noqa: E402
from devdocs.service import NO_INDEX_MESSAGE, Service  # noqa: E402


def build_fixture_index(directory):
    srcs, _ = config.load_sources(FIXTURE_CONFIG)
    return store.build(srcs, directory, log=lambda s: None)


class TokenizeTest(unittest.TestCase):
    def test_identifier_whole_and_parts(self):
        self.assertEqual(bm25.tokenize("rtnl_link_get_kernel"),
                         ["rtnl_link_get_kernel", "rtnl", "link", "get", "kernel"])

    def test_lowercase_and_stopwords(self):
        self.assertEqual(bm25.tokenize("The RTM_NEWLINK message"), ["rtm_newlink", "rtm", "newlink", "message"])

    def test_hangul_is_skipped_but_identifiers_kept(self):
        self.assertEqual(bm25.tokenize("링크 MTU 바꾸기 nlx_link_set_mtu"),
                         ["mtu", "nlx_link_set_mtu", "nlx", "link", "set", "mtu"])

    def test_names_of(self):
        self.assertEqual(bm25.names_of("man:waitpid.2#ERRORS", "waitpid.2"), {"errors", "waitpid"})
        self.assertEqual(bm25.names_of("gir:Gio-2.0#g_dbus_proxy_call-2", "Gio-2.0"), {"g_dbus_proxy_call"})
        self.assertEqual(bm25.names_of("man:waitpid.2#ERRORS~3", "waitpid.2"), {"errors", "waitpid"})


class ConfigTest(unittest.TestCase):
    def test_relative_paths_resolve_against_config(self):
        srcs = config.parse_sources('[[sources]]\nname="k"\ntype="rst"\npaths=["docs"]\n', "/base")
        self.assertEqual(srcs[0].paths, ["/base/docs"])

    def test_versioned_source_name(self):
        text = '[[sources]]\nname="libnl-3.9"\ntype="cdoc"\npaths=["v"]\nexclude=["*/tests/*"]\n'
        srcs = config.parse_sources(text, "/base")
        self.assertEqual((srcs[0].name, srcs[0].exclude), ("libnl-3.9", ["*/tests/*"]))

    def test_undocumented_option(self):
        base = '[[sources]]\nname="libnl"\ntype="cdoc"\npaths=["v"]\n'
        self.assertTrue(config.parse_sources(base, "/b")[0].undocumented)
        self.assertFalse(config.parse_sources(base + "undocumented=false\n", "/b")[0].undocumented)
        with self.assertRaises(config.ConfigError):
            config.parse_sources(base + 'undocumented="no"\n', "/b")

    def test_errors(self):
        bad = [
            "",
            '[[sources]]\nname="a b"\ntype="man"\npaths=["x"]\n',
            '[[sources]]\nname="a"\ntype="pdf"\npaths=["x"]\n',
            '[[sources]]\nname="a"\ntype="man"\npaths=["x"]\n[[sources]]\nname="a"\ntype="rst"\npaths=["y"]\n',
            '[[sources]]\nname="a"\ntype="man"\n',
        ]
        for text in bad:
            with self.assertRaises(config.ConfigError, msg=text):
                config.parse_sources(text, "/")

    def test_index_dir_env(self):
        old = os.environ.get("DEV_DOCS_INDEX")
        try:
            os.environ["DEV_DOCS_INDEX"] = "/tmp/x-dev-docs"
            self.assertEqual(config.index_dir(), "/tmp/x-dev-docs")
            os.environ["DEV_DOCS_INDEX"] = ""
            self.assertTrue(config.index_dir().endswith(os.path.join("claude-lab", "dev-docs")))
        finally:
            if old is None:
                os.environ.pop("DEV_DOCS_INDEX", None)
            else:
                os.environ["DEV_DOCS_INDEX"] = old

    def test_default_config_is_valid(self):
        srcs = config.parse_sources(config.DEFAULT_SOURCES_TOML, "/")
        self.assertEqual([s.name for s in srcs], ["man"])


class ManTest(unittest.TestCase):
    def test_sections_and_markup(self):
        with open(os.path.join(FIXTURES, "man", "man7", "nlxlink.7"), encoding="utf-8") as fh:
            parsed = dict(sources.parse_man(fh.read()))
        self.assertIn("DESCRIPTION", parsed)
        self.assertIn("SEE ALSO", parsed)
        desc = parsed["DESCRIPTION"]
        self.assertIn("The nlx family carries link requests", desc)
        self.assertIn("NLX_CMD_SETMTU\nChange the MTU", desc)
        self.assertNotIn("\\f", desc)
        self.assertIn("2^32", parsed["NOTES"])
        self.assertIn("nlx_sock_alloc(3)", parsed["SEE ALSO"])

    def test_nofill_and_table(self):
        with open(os.path.join(FIXTURES, "man", "man2", "frobctl.2"), encoding="utf-8") as fh:
            parsed = dict(sources.parse_man(fh.read()))
        self.assertIn("int frobctl(int fd, unsigned int op, void *arg);", parsed["SYNOPSIS"])
        self.assertIn("FROB_GET_SPIN | read the spin rate", parsed["DESCRIPTION"])
        self.assertIn("-1 is returned", parsed["RETURN VALUE"])

    def test_reader_gz_alias_symlink_and_colophon(self):
        with tempfile.TemporaryDirectory() as tmp:
            man7 = os.path.join(tmp, "man7")
            os.makedirs(man7)
            src = os.path.join(FIXTURES, "man", "man7", "nlxlink.7")
            with open(src, "rb") as fh, gzip.open(os.path.join(man7, "nlxlink.7.gz"), "wb") as out:
                out.write(fh.read())
            shutil.copy(os.path.join(FIXTURES, "man", "man7", "nlx.7"), man7)  # .so alias
            os.symlink("nlxlink.7.gz", os.path.join(man7, "nlxlink2.7.gz"))
            open(os.path.join(man7, "skip.7pm"), "w").close()
            src_cfg = config.Source(name="man", type="man", paths=[tmp], sections=["7"])
            chunks = list(sources.read_source(src_cfg))
        ids = [c.doc_id for c in chunks]
        self.assertEqual(ids[0], "man:nlxlink.7#NAME")
        self.assertIn("man:nlxlink.7#SEE-ALSO", ids)
        self.assertFalse(any("COLOPHON" in i for i in ids))
        self.assertFalse(any(i.startswith(("man:nlx.7", "man:nlxlink2")) for i in ids))


class RstTest(unittest.TestCase):
    def test_headings_and_roles(self):
        with open(os.path.join(FIXTURES, "kernel", "networking", "nlx-offload.rst"), encoding="utf-8") as fh:
            parsed = sources.parse_rst(fh.read())
        titles = [t for t, _ in parsed]
        self.assertEqual(titles, ["NLX checksum offload", "Feature bits", "Turning offload off", "Debugging"])
        body = dict(parsed)["Feature bits"]
        self.assertIn("User space reads the mask with nlx_link_get_features.", body)
        self.assertNotIn("``", body)
        self.assertNotIn("SPDX", dict(parsed)["NLX checksum offload"])


class GirTest(unittest.TestCase):
    def test_functions_types_constants(self):
        src = config.Source(name="gir", type="gir", paths=[os.path.join(FIXTURES, "gir")])
        chunks = {c.doc_id: c for c in sources.read_source(src)}
        call = chunks["gir:Frob-1.0#frob_proxy_call_sync"]
        self.assertTrue(call.text.startswith(
            "FrobVariant* frob_proxy_call_sync (FrobProxy* proxy, const gchar* method, FrobVariant* parameters);"))
        self.assertIn("Returns (transfer full, nullable): the reply tuple", call.text)
        self.assertIn("- parameters (transfer none, nullable): a tuple; if it is floating", call.text)
        self.assertIn("Signals:\n- spun: Emitted after each spin.", chunks["gir:Frob-1.0#FrobProxy"].text)
        self.assertIn("#define FROB_SPIN_MAX 42", chunks["gir:Frob-1.0#FROB_SPIN_MAX"].text)


class CdocTest(unittest.TestCase):
    def test_functions_macros_groups(self):
        with open(os.path.join(FIXTURES, "libnlx", "lib", "link.c"), encoding="utf-8") as fh:
            parsed = {a: b for a, _, b in sources.parse_cdoc(fh.read())}
        self.assertEqual(sorted(parsed), ["group-link", "nlx_link_get_features", "nlx_link_set_mtu"])
        self.assertTrue(parsed["nlx_link_set_mtu"].startswith(
            "int nlx_link_set_mtu(struct nlx_sock *sk, int ifindex, unsigned int mtu);"))
        self.assertIn("-NLX_EBUSY if the link is up", parsed["nlx_link_set_mtu"])
        with open(os.path.join(FIXTURES, "libnlx", "include", "nlx", "link.h"), encoding="utf-8") as fh:
            header = sources.parse_cdoc(fh.read())
        self.assertEqual([a for a, _, _ in header], ["NLX_MTU_MAX", "nlx_link_down"])

    def test_definitions_without_doc_comment(self):
        text = """static int helper(int a)
{
\treturn a;
}

int proto_only(int a);

int one_line(struct x *x, int a)
{
\treturn helper(a);
}

unsigned int *
gnu_style(struct x *x,
\t  int a)
{
\tif (a) {
\t\treturn 0;
\t}
\treturn 1;
}

static inline int
also_static(void)
{
\treturn 0;
}

int long_one(void)
{
""" + "\tcall();\n" * 70 + "}\n"
        defs = {name: (sig, body) for name, sig, body in sources.parse_cdefs(text)}
        self.assertEqual(sorted(defs), ["gnu_style", "long_one", "one_line"])
        self.assertEqual(defs["one_line"][0], "int one_line(struct x *x, int a);")
        self.assertEqual(defs["gnu_style"][0], "unsigned int * gnu_style(struct x *x, int a);")
        self.assertTrue(defs["gnu_style"][1].startswith("{") and defs["gnu_style"][1].endswith("}"))
        long_body = defs["long_one"][1].splitlines()
        self.assertEqual(len(long_body), sources.BODY_LINES + 2)
        self.assertIn("more lines", long_body[-2])

    def test_reader_skips_names_documented_elsewhere(self):
        src = config.Source(name="libnl", type="cdoc", paths=[os.path.join(FIXTURES, "libnlx")])
        chunks = {c.doc_id: c for c in sources.read_cdoc(src)}
        flush = chunks["libnl:libnlx/lib/link.c#nlx_link_flush_stats"]
        self.assertEqual(flush.kind, "source")
        self.assertTrue(flush.text.startswith(
            "int nlx_link_flush_stats(struct nlx_sock *sk, int ifindex, unsigned int flags);"))
        self.assertIn("No doc comment", flush.text)
        self.assertIn("NLX_CMD_FLUSHSTATS", flush.text)
        # nlx_link_down is documented in the header, so its bare .c definition adds nothing
        self.assertEqual(chunks["libnl:libnlx/include/nlx/link.h#nlx_link_down"].kind, "doc")
        self.assertNotIn("libnl:libnlx/lib/link.c#nlx_link_down", chunks)
        self.assertEqual({c.kind for d, c in chunks.items() if d != flush.doc_id}, {"doc"})
        off = config.Source(name="libnl", type="cdoc", paths=src.paths, undocumented=False)
        self.assertEqual({c.kind for c in sources.read_cdoc(off)}, {"doc"})


class SplitTest(unittest.TestCase):
    """Long man page sections and rst headings become parts that get_doc can return whole."""

    FILLER = "Filler words about nothing in particular. " * 12  # about 500 characters

    def test_short_text_is_kept_whole(self):
        self.assertEqual(sources.split_text("one\n\ntwo", 100), ["one\n\ntwo"])

    def test_no_text_is_lost_and_parts_fit(self):
        text = "\n\n".join(f"PR_OPT_{i}\n{self.FILLER}" for i in range(40))
        parts = sources.split_text(text, 3000)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 3000 for p in parts))
        self.assertEqual("\n\n".join(parts), text)

    def test_item_stays_with_its_tag(self):
        # An option of two paragraphs that crosses the limit moves to the next part as a whole.
        text = "\n\n".join(["PR_ONE\n" + "a" * 1500, "PR_TWO\n" + "b" * 1000, "still about PR_TWO " + "c" * 900])
        parts = sources.split_text(text, 3000)
        self.assertEqual(len(parts), 2)
        self.assertTrue(parts[1].startswith("PR_TWO\n"))
        self.assertIn("still about PR_TWO", parts[1])

    def test_rst_item_stays_with_its_indented_body(self):
        text = "\n\n".join(["opt_one - INTEGER\n\t" + "a" * 1500, "opt_two - INTEGER\n\t" + "b" * 1000,
                            "\tDefault: 0 " + "c" * 900])
        parts = sources.split_text(text, 3000)
        self.assertEqual(len(parts), 2)
        self.assertTrue(parts[1].startswith("opt_two - INTEGER"))

    def test_one_huge_paragraph(self):
        lines = "\n".join("line %d" % i for i in range(2000))
        parts = sources.split_text(lines, 3000)
        self.assertTrue(all(len(p) <= 3000 for p in parts))
        self.assertEqual("\n".join(parts), lines)
        self.assertEqual("".join(sources.split_text("x" * 7000, 3000)), "x" * 7000)

    def test_end_of_long_section_is_searchable_and_readable(self):
        # As in prctl(2): the answer sits far past get_doc's 20,000 character cap.
        with tempfile.TemporaryDirectory() as tmp:
            man2 = os.path.join(tmp, "man", "man2")
            os.makedirs(man2)
            items = "".join(f".TP\n.B FROB_SET_OPT{i}\n{self.FILLER}\n" for i in range(60))
            with open(os.path.join(man2, "longctl.2"), "w", encoding="utf-8") as fh:
                fh.write(".TH LONGCTL 2\n.SH NAME\nlongctl \\- many options\n.SH DESCRIPTION\n" + items
                         + ".TP\n.B FROB_SET_LASTWORD\nThe setting is cleared for the child of a fork.\n"
                           ".SH ERRORS\nNone.\n")
            src = config.Source(name="man", type="man", paths=[os.path.join(tmp, "man")], sections=["2"])
            index = os.path.join(tmp, "index")
            store.build([src], index, log=lambda s: None)
            svc = Service(index)
            top = svc.search_docs("FROB_SET_LASTWORD")["results"][0]["doc_id"]
            self.assertRegex(top, r"^man:longctl\.2#DESCRIPTION~\d+$")
            doc = svc.get_doc(top)
            self.assertFalse(doc["truncated"])
            self.assertIn("cleared for the child of a fork", doc["text"])
            self.assertEqual(doc["next"], "man:longctl.2#ERRORS")
            # The first part keeps the plain id, so older ids still work, and parts are linked in order.
            first = svc.get_doc("man:longctl.2#DESCRIPTION")
            self.assertEqual(first["next"], "man:longctl.2#DESCRIPTION~2")
            # A query whose expected id is the section counts a hit on any of its parts.
            report = evaluate(svc, [{"id": "q", "query": "FROB_SET_LASTWORD", "kind": "identifier",
                                     "relevant": ["man:longctl.2#DESCRIPTION"]}])
            self.assertEqual(report["queries"][0]["rank"], 1)
            svc.index.close()


class IndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="devdocs-test-")
        cls.result = build_fixture_index(cls.tmp)
        cls.service = Service(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        cls.service.index.close()
        shutil.rmtree(cls.tmp)

    def test_build_summary(self):
        self.assertEqual(self.result["sources"], {"man": 15, "kernel": 4, "libnl": 6, "gir": 4})

    def test_search_identifier(self):
        res = self.service.search_docs("nlx_link_set_mtu")
        self.assertEqual(res["status"], "ok")
        top = res["results"][0]
        self.assertEqual(top["doc_id"], "libnl:libnlx/lib/link.c#nlx_link_set_mtu")
        self.assertEqual(top["source"], "libnl")
        self.assertLessEqual(len(top["snippet"]), 300)
        self.assertEqual(set(top), {"doc_id", "title", "source", "kind", "score", "snippet"})
        self.assertEqual(top["kind"], "doc")

    def test_search_finds_function_without_doc_comment(self):
        res = self.service.search_docs("nlx_link_flush_stats")
        top = res["results"][0]
        self.assertEqual(top["doc_id"], "libnl:libnlx/lib/link.c#nlx_link_flush_stats")
        self.assertEqual(top["kind"], "source")
        doc = self.service.get_doc(top["doc_id"])
        self.assertEqual(doc["kind"], "source")
        self.assertIn("return send_simple(sk, NLX_CMD_FLUSHSTATS);", doc["text"])
        # a documented function still comes first for its own name
        self.assertEqual(self.service.search_docs("nlx_link_down")["results"][0]["doc_id"],
                         "libnl:libnlx/include/nlx/link.h#nlx_link_down")

    def test_source_chunks_rank_lower(self):
        hits = self.service.index.search("send_simple", 10)
        source_hit = next(h for h in hits if h["kind"] == "source")
        raw = bm25.search(bm25.tokenize("send_simple"), self.service.index.postings, self.service.index.lengths,
                          self.service.index.meta["avgdl"], 50)
        num = self.service.index.db.execute("SELECT num FROM docs WHERE doc_id=?",
                                            (source_hit["doc_id"],)).fetchone()[0]
        raw_score = dict(raw)[num]
        self.assertAlmostEqual(source_hit["score"], round(raw_score * store.SOURCE_WEIGHT, 3), places=3)

    def test_search_source_filter_and_k(self):
        res = self.service.search_docs("link", source="man", k=50)
        self.assertTrue(res["results"])
        self.assertTrue(all(r["source"] == "man" for r in res["results"]))
        self.assertLessEqual(len(res["results"]), 20)
        bad = self.service.search_docs("link", source="nope")
        self.assertEqual(bad["status"], "error")
        self.assertIn("man", bad["sources"])

    def test_search_no_match_and_empty(self):
        res = self.service.search_docs("zzzz_not_there")
        self.assertEqual(res["results"], [])
        self.assertIn("identifier", res["message"])
        self.assertEqual(self.service.search_docs("  ")["status"], "error")

    def test_get_doc_neighbours_and_truncation(self):
        doc = self.service.get_doc("man:nlxlink.7#DESCRIPTION")
        self.assertEqual(doc["status"], "ok")
        self.assertEqual(doc["prev"], "man:nlxlink.7#SYNOPSIS")
        self.assertEqual(doc["next"], "man:nlxlink.7#ERRORS")
        self.assertFalse(doc["truncated"])
        short = self.service.get_doc("man:nlxlink.7#DESCRIPTION", max_chars=200)
        self.assertTrue(short["truncated"])
        self.assertEqual(len(short["text"]), 200)
        first = self.service.get_doc("man:frobctl.2#NAME")
        self.assertIsNone(first["prev"])

    def test_get_doc_not_found(self):
        res = self.service.get_doc("man:nlxlink.7#NOPE")
        self.assertEqual(res["status"], "not_found")
        self.assertIn("man:nlxlink.7#NAME", res["similar"])

    def test_get_doc_not_found_same_anchor(self):
        # A path guessed without its top folder still points to the right chunk.
        res = self.service.get_doc("libnl:lib/link.c#nlx_link_set_mtu")
        self.assertEqual(res["status"], "not_found")
        self.assertIn("libnl:libnlx/lib/link.c#nlx_link_set_mtu", res["similar"])

    def test_list_sources(self):
        res = self.service.list_sources()
        self.assertEqual(res["n_docs"], 29)
        self.assertEqual([s["name"] for s in res["sources"]], ["gir", "kernel", "libnl", "man"])

    def test_fixture_recall(self):
        report = evaluate(self.service, load_queries(FIXTURE_QUERIES))
        self.assertGreaterEqual(report["summary"]["kind=identifier"]["recall@5"], 0.9)
        self.assertEqual(report["relevant_missing_from_index"], [])


class NoIndexTest(unittest.TestCase):
    def test_tools_answer_without_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = Service(os.path.join(tmp, "missing"))
            for res in (svc.search_docs("x"), svc.get_doc("man:x.7#NAME"), svc.list_sources()):
                self.assertEqual(res["status"], "no_index")
                self.assertEqual(res["message"], NO_INDEX_MESSAGE)
                self.assertIn("dev-docs index", res["message"])
                self.assertIn("devdocs_cli.py", res["index_command"])
                self.assertTrue(res["index_command"].endswith(" index"))


class OldFormatTest(unittest.TestCase):
    def test_index_from_older_version_asks_for_rebuild(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            build_fixture_index(tmp)
            db = sqlite3.connect(store.index_file(tmp))
            db.execute("UPDATE meta SET value='1' WHERE key='format'")
            db.commit()
            db.close()
            res = Service(tmp).search_docs("nlx_link_set_mtu")
            self.assertEqual(res["status"], "no_index")
            self.assertTrue(res["index_command"].endswith(" index"))


class RebuildTest(unittest.TestCase):
    def test_reader_picks_up_new_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = Service(tmp)
            self.assertEqual(svc.list_sources()["status"], "no_index")
            build_fixture_index(tmp)
            self.assertEqual(svc.list_sources()["n_docs"], 29)
            only_gir = [s for s in config.load_sources(FIXTURE_CONFIG)[0] if s.name == "gir"]
            time.sleep(0.01)
            store.build(only_gir, tmp, log=lambda s: None)
            os.utime(store.index_file(tmp), (time.time() + 5, time.time() + 5))
            self.assertEqual(svc.list_sources()["n_docs"], 4)
            svc.index.close()
            self.assertEqual([f for f in os.listdir(tmp)], ["index.sqlite"])


class CliTest(unittest.TestCase):
    def test_index_search_eval(self):
        cli = os.path.join(SERVER, "devdocs_cli.py")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, DEV_DOCS_INDEX=tmp)
            run = lambda *a: subprocess.run([sys.executable, "-I", cli, *a], env=env,  # noqa: E731
                                            capture_output=True, text=True, timeout=60)
            self.assertEqual(run("search", "x").returncode, 1)
            built = run("index", "--config", FIXTURE_CONFIG)
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertIn("indexed 29 chunks", built.stderr)
            found = run("search", "frob_proxy_call_sync", "--json")
            self.assertEqual(json.loads(found.stdout)["results"][0]["doc_id"], "gir:Frob-1.0#frob_proxy_call_sync")
            ev = run("eval", FIXTURE_QUERIES)
            self.assertIn("kind=identifier", ev.stdout)


class WindowsTest(unittest.TestCase):
    """Doc ids and exclude globs use "/" on every OS, and the CLI prints under a legacy code page."""

    def test_relative_paths_use_slashes(self):
        import ntpath
        rel = sources._rel(r"C:\Users\me\docs\libnl-3.9.0\lib\route\link.c", r"C:\Users\me\docs", ntpath)
        self.assertEqual(rel, "libnl-3.9.0/lib/route/link.c")
        src = config.Source(name="libnl", type="cdoc", paths=[], exclude=["*/tests/*"])
        self.assertFalse(sources._matches(sources._rel(r"C:\d\libnl\tests\t.c", r"C:\d", ntpath), src))

    def test_cli_prints_emoji_under_cp949(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYTHONIOENCODING="cp949", DEV_DOCS_INDEX=os.path.join(tmp, "\U0001f680"))
            proc = subprocess.run([sys.executable, os.path.join(SERVER, "devdocs_cli.py"), "search", "x", "--json"],
                                  capture_output=True, env=env)
            self.assertNotIn(b"UnicodeEncodeError", proc.stderr)
            self.assertIn("\U0001f680".encode("utf-8"), proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
