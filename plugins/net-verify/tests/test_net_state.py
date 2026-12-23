"""Unit tests for net-verify (SPEC-005). Run from the repository root:

    python3 -I plugins/net-verify/tests/test_net_state.py

No board, no adb and no root needed: a stand-in adb server answers the gate, and stand-in tools answer the script.
The numbers in the comments are the completion criteria of SPEC-005. The gate tests also run on Windows.
"""
import contextlib
import io
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
import net_state  # noqa: E402

SCRIPT = os.path.join(SCRIPTS, "net-state.sh")
SHELLS = [[s] for s in ("/bin/sh",) if os.path.exists(s)] + ([["busybox", "sh"]] if shutil.which("busybox") else [])
GOOD = b"## rule\n$ ip rule show\n0:\tfrom all lookup local\n## end rc=0\n"


class FakeAdb:
    """An adb server with one board. Notes every service asked for and what the board's shell was sent."""

    def __init__(self, output=GOOD, device="board1", then_reset=False):
        self.output, self.device, self.then_reset = output, device, then_reset
        self.services, self.stdin = [], b""
        self.server = socket.create_server(("127.0.0.1", 0))
        self.where = "127.0.0.1:%d" % self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(5)
                with contextlib.suppress(OSError, ValueError):
                    self._talk(conn)

    def _talk(self, conn):
        while True:
            size = conn.recv(4)
            if not size:
                return
            service = conn.recv(int(size, 16)).decode()
            self.services.append(service)
            if service == "host:transport:" + self.device:
                conn.sendall(b"OKAY")
            elif service.startswith("exec:"):
                conn.sendall(b"OKAY")
                self.stdin = b""
                while not self.stdin.endswith(b'\nmain "$@"\n'):
                    self.stdin += conn.recv(65536)
                conn.sendall(self.output)
                if self.then_reset:
                    # Linger for 0 seconds: closing sends a reset. Windows keeps the two fields as shorts.
                    linger = struct.pack("hh" if os.name == "nt" else "ii", 1, 0)
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
                return
            else:
                why = b"device '%s' not found" % service.rpartition(":")[2].encode()
                conn.sendall(b"FAIL%04x" % len(why) + why)
                return

    def close(self):
        self.server.close()


def script_bytes(settings=None):
    with open(SCRIPT, "rb") as handle:
        return net_state.board_script(settings or net_state.DEFAULTS, handle.read())


class GateCase(unittest.TestCase):
    """A gate on a free port in front of a FakeAdb, and the reader talking to it."""

    def start(self, adb=None, timeout=5, **fake):
        self.fake = FakeAdb(**fake)
        self.addCleanup(self.fake.close)
        board = net_state.Board("board1", script_bytes(), adb or self.fake.where, timeout)
        self.gate = net_state.listen(0, None)
        self.addCleanup(self.gate.close)
        self.where = "127.0.0.1:%d" % self.gate.getsockname()[1]
        self.addCleanup(setattr, net_state, "log", net_state.log)
        net_state.log = lambda text: None

        def run():
            with contextlib.suppress(OSError):
                net_state.serve(self.gate, board)
        threading.Thread(target=run, daemon=True).start()

    def raw(self, data):
        with socket.create_connection(("127.0.0.1", int(self.where.rpartition(":")[2])), 10) as sock:
            sock.sendall(data)
            sock.shutdown(socket.SHUT_WR)
            got = b""
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    return got
                got += chunk

    def read(self, *names):
        done = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "net_state.py"), "read", "--gate",
                               self.where, *names], capture_output=True, timeout=30)
        return done.returncode, done.stdout, done.stderr.decode()


class Gate(GateCase):
    def test_reads_and_passes_the_exit_code_on(self):
        self.start()
        self.assertEqual(self.read("rule")[:2], (0, GOOD))
        self.fake.output = GOOD.replace(b"rc=0", b"rc=1")
        self.assertEqual(self.read("rule", "route")[0], 1)
        self.assertEqual(self.fake.services[-1], "exec:sh -s -- rule route | cat")

    def test_sends_the_settings_and_the_whole_script(self):
        self.start()
        self.read("clat")
        self.assertTrue(self.fake.stdin.startswith(b"NET_STATE_CLAT_IFACES='v4-* clat*'\n"))
        self.assertTrue(self.fake.stdin.endswith(b'\nmain "$@"\n'))

    def test_net_009_nothing_reaches_the_board_unless_every_name_is_on_the_list(self):
        self.start()
        bad = [b"reboot\n", b"rule;id\n", b"rule; id\n", b"$(id)\n", b"`id`\n", b"rule|sh\n", b"rule\nreboot\n",
               b"rule\n\n", b"-s\n", b"--help\n", b"rule -x\n", b"\n", b" \n", b"", b"rule", b"rule  route\n",
               b" rule\n", b"rule \n", b"rule\t\n", b"rule\r\n", b"RULE\n", b"rule\0\n", b"\xff\xfe\n"]
        for request in bad:
            with self.subTest(request=request[:40]):
                self.assertTrue(self.raw(request).endswith(b"\n## end rc=64\n"))
        # Too long: the gate stops reading, so its answer may be lost with the connection.
        for request in (b"rule " * 60 + b"rule\n", b"rule " * 100000 + b"\n"):
            with contextlib.suppress(OSError):
                self.assertTrue(self.raw(request).endswith(b"\n## end rc=64\n"))
        self.assertEqual(self.fake.services, [])

    def test_net_009_reader_refuses_before_sending(self):
        self.start()
        for name in ("reboot", "rule;id", "", "rule\nreboot"):
            self.assertEqual(self.read(name)[0], 64)
        self.assertEqual(self.fake.services, [])

    def test_net_010_adb_client_gets_nowhere(self):
        self.start()
        self.assertFalse(self.raw(b"000chost:version").startswith(b"OKAY"))
        self.assertFalse(self.raw(b"0012host:transport-any").startswith(b"OKAY"))
        self.assertEqual(self.fake.services, [])

    def test_net_013_cut_off_output_is_reported(self):
        for output in (b"## rule\n$ ip rule show\n0:\tfrom all", b"## rule\n", b"", GOOD[:-1].replace(b"## end", b"##end")):
            with self.subTest(output=output):
                self.start(output=output)
                code, out, err = self.read("rule")
                self.assertEqual(code, 70)
                self.assertIn("cut off", err)
                self.assertNotIn(b"## end rc=", out)

    def test_net_013_connection_reset_and_a_slow_board(self):
        self.start(output=b"## rule\nhalf\n", then_reset=True)
        self.assertEqual(self.read("rule")[0], 70)
        slow = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(slow.close)

        def stall():
            conn, _ = slow.accept()
            for _ in range(2):
                conn.recv(int(conn.recv(4), 16))
                conn.sendall(b"OKAY")
            self.addCleanup(conn.close)
        threading.Thread(target=stall, daemon=True).start()
        self.start(adb="127.0.0.1:%d" % slow.getsockname()[1], timeout=1)
        self.assertEqual(self.read("rule")[0], 70)

    def test_net_013_end_mark_only_counts_at_the_very_end(self):
        self.start(output=GOOD + b"more\n")
        self.assertEqual(self.read("rule")[0], 70)

    def test_net_013_gate_gone_while_reading(self):
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def half():
            conn, _ = server.accept()
            conn.recv(100)
            conn.sendall(b"## rule\nhalf")
            conn.close()
        threading.Thread(target=half, daemon=True).start()
        self.where = "127.0.0.1:%d" % server.getsockname()[1]
        self.assertEqual(self.read("rule")[0], 70)

    def test_net_014_board_or_adb_server_missing(self):
        self.start(device="another")
        code, out, _ = self.read("rule")
        self.assertEqual(code, 69)
        self.assertIn(b"device 'board1' not found", out)
        self.fake.close()
        with socket.create_server(("127.0.0.1", 0)) as unused:
            free = "127.0.0.1:%d" % unused.getsockname()[1]
        self.start(adb=free)
        code, out, _ = self.read("rule")
        self.assertEqual(code, 69)
        self.assertIn(b"adb start-server", out)

    def test_net_014_no_gate(self):
        with socket.create_server(("127.0.0.1", 0)) as unused:
            self.where = "127.0.0.1:%d" % unused.getsockname()[1]
        code, _, err = self.read("rule")
        self.assertEqual(code, 69)
        self.assertIn("SSH tunnel", err)

    def test_net_015_never_asks_the_adb_server_for_its_version_or_to_stop(self):
        self.start()
        self.read("all")
        self.assertEqual(self.fake.services, ["host:transport:board1", "exec:sh -s -- all | cat"])

    def test_control_characters_are_replaced(self):
        self.start(output=b"## link\r\nalias \x1b[2J\x07x\ty\r\n## end rc=0\r\n")
        self.assertEqual(self.read("link")[:2], (0, b"## link\nalias ?[2J?x\ty\n## end rc=0\n"))

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "no Unix sockets here")
    def test_unix_socket_is_for_its_owner_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s")
            with contextlib.closing(net_state.listen(None, path)):
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
                net_state.open_socket(path, 1).close()


class Settings(unittest.TestCase):
    def test_example_file_is_valid_and_equals_the_defaults(self):
        with open(os.path.join(HERE, "..", "examples", "net-state.conf"), encoding="utf-8") as handle:
            self.assertEqual(net_state.parse_config(handle.read()), net_state.DEFAULTS)

    def test_windows_file(self):
        self.assertEqual(net_state.parse_config("\ufeffserial=abc123\r\nclat_ifaces = v4-*\r\n")["serial"], "abc123")

    def test_net_012_strange_settings_stop_the_gate(self):
        for text in ("colour=red", "clat_ifaces=$(id)", "clat_ifaces=v4';id;'", "clat_procs=a`id`", "serial=a b",
                     "serial=-x", "bpf_maps=/etc/shadow", "bpf_maps=/sys/fs/bpf/../../etc/x", "bpf_maps=/sys/fs/bpf",
                     "mask=maybe", "rule", "; reboot", "mask=off\nmask=off"):
            with self.subTest(text=text), self.assertRaises(net_state.ConfigError):
                net_state.parse_config(text)

    def test_net_012_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "c")
            for text, extra in (("clat_ifaces=$(id)", ["--serial", "x"]), ("", []), ("mask=on", ["--serial", "x"]),
                                ("", ["--serial", "x;id"])):
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(text)
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(net_state.main(["gate", "--config", path, "--port", "0", *extra]), 2)

    def test_crlf_checkout(self):
        self.assertNotIn(b"\r", net_state.board_script(net_state.DEFAULTS, b"a\r\nb\r\n"))


@unittest.skipUnless(SHELLS, "no sh here")
class Script(unittest.TestCase):
    """net-state.sh with stand-in tools, once per shell found."""

    def run_script(self, *names, tools=None, stdin=False, env=None):
        """Yield (exit code, output) for each shell. tools maps a tool name to a shell body."""
        with tempfile.TemporaryDirectory() as folder:
            for tool, body in (tools or {}).items():
                path = os.path.join(folder, tool)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write("#!/bin/sh\n" + body + "\n")
                os.chmod(path, 0o755)
            for tool in ("cat", "sed", "wc", "ls", "grep", "sleep", "timeout", "true", "uname"):
                if tool not in (tools or {}):
                    os.symlink(shutil.which(tool), os.path.join(folder, tool))
            with open(SCRIPT, encoding="utf-8") as handle:
                text = handle.read()
            line = next(x for x in text.splitlines() if x.startswith("PATH="))
            places = line[len("PATH="):]
            self.assertEqual(text.count(places.replace(":", " ")), 1)
            text = text.replace(places, folder).replace(places.replace(":", " "), folder)
            for shell in SHELLS:
                shell = [shutil.which(shell[0]), *shell[1:]]
                if stdin:
                    command, feed = [*shell, "-s", "--", *names], text
                else:
                    path = os.path.join(folder, "script")
                    with open(path, "w", encoding="utf-8") as handle:
                        handle.write(text)
                    command, feed = [*shell, path, *names], None
                done = subprocess.run(command, input=feed, stdin=None if stdin else subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                                      env=dict(os.environ, **(env or {})), timeout=60)
                yield done.returncode, done.stdout

    def test_help_from_a_file_and_from_stdin(self):
        for stdin in (False, True):
            for code, out in self.run_script("help", stdin=stdin):
                self.assertEqual(code, 0)
                self.assertTrue(out.startswith("## help\n") and out.endswith("## end rc=0\n"), out)

    def test_same_names_in_script_and_gate(self):
        for _, out in self.run_script():
            self.assertEqual(sorted(out.splitlines()[0].replace("names: ", "").split()), sorted(net_state.NAMES))

    def test_net_009_bad_name_runs_nothing(self):
        for names in ((), ("reboot",), ("rule", "x;id"), ("rule", "$(id)"), ("",), ("rule route",), ("read_rule",)):
            for code, out in self.run_script(*names, tools={"ip": "echo RAN"}):
                self.assertEqual(code, 64, names)
                self.assertNotIn("RAN", out)
                self.assertTrue(out.endswith("## end rc=64\n"))

    def test_net_005_missing_tool_and_the_rest_goes_on(self):
        for code, out in self.run_script("nft", "rule", tools={"ip": "echo 0: from all"}):
            self.assertEqual(code, 1)
            self.assertIn("$ nft list ruleset\n[missing] nft\n", out)
            self.assertIn("$ ip rule show\n0: from all\n", out)

    def test_net_008_empty_is_not_missing(self):
        for code, out in self.run_script("nft", tools={"nft": ":"}):
            self.assertEqual((code, out), (0, "## nft\n$ nft list ruleset\n[empty]\n## end rc=0\n"))

    def test_net_007_denied(self):
        for message in ("Operation not permitted (you must be root)", "Permission denied"):
            for code, out in self.run_script("nft", tools={"nft": f"echo '{message}' >&2; exit 1"}):
                self.assertEqual((code, out), (1, "## nft\n$ nft list ruleset\n[denied]\n## end rc=1\n"))

    def test_failed_shows_the_first_error_line(self):
        for code, out in self.run_script("nft", tools={"nft": "echo; echo 'no such thing' >&2; echo more; exit 3"}):
            self.assertEqual(code, 1)
            self.assertIn("[failed rc=3] no such thing\n", out)

    def test_net_006_basic(self):
        ip = 'case "$*" in *-d*) echo "ip: invalid option -- d" >&2; exit 1 ;; *) echo "1: lo" ;; esac'
        for code, out in self.run_script("link", tools={"ip": ip}):
            self.assertEqual((code, out), (0, "## link\n$ ip link show\n[basic]\n1: lo\n## end rc=0\n"))

    def test_truncated(self):
        tool = 'i=0; while [ $i -lt 2005 ]; do echo "line $i"; i=$((i+1)); done'
        for code, out in self.run_script("nft", tools={"nft": tool}):
            self.assertEqual(code, 0)
            self.assertIn("line 1999\n[truncated 5]\n## end rc=0\n", out)

    @unittest.skipUnless(shutil.which("timeout"), "no timeout here")
    def test_a_hanging_command_is_stopped(self):
        for code, out in self.run_script("nft", tools={"nft": "exec sleep 30"}):
            self.assertEqual(code, 1)
            self.assertIn("[failed rc=", out)

    @unittest.skipUnless(os.path.isdir("/proc/self"), "no /proc here")
    def test_clat_process(self):
        with subprocess.Popen(["sleep", "60"]) as child:
            try:
                env = {"NET_STATE_CLAT_PROCS": "sleep nosuchdaemon", "NET_STATE_CLAT_IFACES": "nosuch*"}
                for code, out in self.run_script("clat", env=env):
                    self.assertEqual(code, 0, out)
                    self.assertIn("interfaces matching: nosuch*\n[empty]\n", out)
                    self.assertRegex(out, r"(?m)^sleep: running, pid.* %d\b" % child.pid)
                    self.assertIn("nosuchdaemon: not running\n", out)
            finally:
                child.kill()

    def test_bpf_maps_outside_bpffs_are_refused(self):
        env = {"NET_STATE_BPF_MAPS": "/etc/shadow /sys/fs/bpf/../x /sys/fs/bpf/ok"}
        for code, out in self.run_script("bpf", tools={"bpftool": 'echo "ran $*"'}, env=env):
            self.assertEqual(code, 1)
            self.assertNotRegex(out, r"ran .*(shadow|\.\.)")
            self.assertIn("ran map dump pinned /sys/fs/bpf/ok\n", out)


if __name__ == "__main__":
    unittest.main()
