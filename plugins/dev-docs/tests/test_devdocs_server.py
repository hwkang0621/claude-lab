"""Start the real MCP server with uv and talk to it over stdio (JSON-RPC, no SDK on the test side).

Run from the repository root:  python3 -I plugins/dev-docs/tests/test_devdocs_server.py
Skips (exit 0) when `uv` is not installed. The first run downloads the MCP SDK into uv's cache.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(HERE, "..", "server")
SERVER = os.path.join(SERVER_DIR, "devdocs_server.py")
FIXTURE_CONFIG = os.path.join(HERE, "fixtures", "dev-docs.toml")
sys.path.insert(0, SERVER_DIR)

from devdocs import config, store  # noqa: E402

UV = shutil.which("uv")
TIMEOUT = 300  # first start downloads the SDK


class Stdio:
    def __init__(self, env):
        self.proc = subprocess.Popen([UV, "run", "--quiet", "--script", SERVER], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
        self.next_id = 0
        self.stderr = []
        threading.Thread(target=lambda: self.stderr.extend(self.proc.stderr), daemon=True).start()

    def send(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self.next_id += 1
            msg["id"] = self.next_id
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        if notify:
            return None
        result = {}

        def read():
            for line in self.proc.stdout:
                reply = json.loads(line)
                if reply.get("id") == msg["id"]:
                    result["reply"] = reply
                    return

        t = threading.Thread(target=read, daemon=True)
        t.start()
        t.join(TIMEOUT)
        if "reply" not in result:
            raise AssertionError(f"no reply to {method}; server stderr:\n{''.join(self.stderr)[-3000:]}")
        return result["reply"]

    def call(self, tool, args):
        reply = self.send("tools/call", {"name": tool, "arguments": args})
        res = reply["result"]
        if res.get("structuredContent") is not None:
            return res["structuredContent"]
        return json.loads(res["content"][0]["text"])

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
        self.proc.stderr.close()


@unittest.skipIf(UV is None, "uv is not installed")
class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="devdocs-srv-")
        srcs, _ = config.load_sources(FIXTURE_CONFIG)
        store.build(srcs, cls.tmp, log=lambda s: None)
        cls.srv = Stdio(dict(os.environ, DEV_DOCS_INDEX=cls.tmp))
        init = cls.srv.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "devdocs-test", "version": "0"}})
        cls.server_info = init["result"]["serverInfo"]
        cls.srv.send("notifications/initialized", notify=True)

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()
        shutil.rmtree(cls.tmp)

    def test_tools_listed_read_only(self):
        self.assertEqual(self.server_info["name"], "devdocs")
        tools = {t["name"]: t for t in self.srv.send("tools/list")["result"]["tools"]}
        self.assertEqual(sorted(tools), ["get_doc", "list_sources", "search_docs"])
        for t in tools.values():
            self.assertTrue(t["annotations"]["readOnlyHint"])
        self.assertIn("query", tools["search_docs"]["inputSchema"]["properties"])
        self.assertEqual(tools["search_docs"]["inputSchema"]["properties"]["k"]["maximum"], 20)

    def test_search_then_get(self):
        res = self.srv.call("search_docs", {"query": "nlx_link_set_mtu", "k": 3})
        self.assertEqual(res["status"], "ok")
        doc_id = res["results"][0]["doc_id"]
        self.assertEqual(doc_id, "libnl:libnlx/lib/link.c#nlx_link_set_mtu")
        doc = self.srv.call("get_doc", {"doc_id": doc_id})
        self.assertIn("int nlx_link_set_mtu(struct nlx_sock *sk, int ifindex, unsigned int mtu);", doc["text"])
        self.assertEqual(doc["next"], "libnl:libnlx/lib/link.c#nlx_link_get_features")

    def test_list_sources(self):
        res = self.srv.call("list_sources", {})
        self.assertEqual(res["n_docs"], 29)


@unittest.skipIf(UV is None, "uv is not installed")
class NoIndexServerTest(unittest.TestCase):
    def test_no_index_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            srv = Stdio(dict(os.environ, DEV_DOCS_INDEX=os.path.join(tmp, "none")))
            try:
                srv.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "devdocs-test", "version": "0"}})
                srv.send("notifications/initialized", notify=True)
                res = srv.call("search_docs", {"query": "fork"})
            finally:
                srv.close()
        self.assertEqual(res["status"], "no_index")
        self.assertIn("dev-docs index", res["message"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
