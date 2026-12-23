"""Board tests for net-verify (SPEC-005): a real adbd in a network namespace stands in for the board.

    sudo python3 -I plugins/net-verify/tests/board/test_board.py

Needs root, adb, adbd, nftables, iptables, iproute2, bpftool, busybox-static and openssh. Every name goes the whole
way: reader, SSH tunnel, gate, adb server, adbd, sh. The numbers are the completion criteria of SPEC-005.
All networks here are made up. With NET_VERIFY_STRICT=1 (CI) a missing piece fails instead of being skipped.
NET_VERIFY_ADBD names another adbd to run.
"""
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
TOOL = os.path.join(SCRIPTS, "net_state.py")
ADBD = os.environ.get("NET_VERIFY_ADBD", "/usr/lib/android-sdk/platform-tools/adbd")
STRICT = os.environ.get("NET_VERIFY_STRICT") == "1"
ADB_PORT, GATE_PORT, SSH_PORT = 15037, 15038, 15022
MARK = "0x10064/0x1ffff"
FIREWALL = """table inet made_up {
 chain first { type filter hook output priority -10; udp dport 9 counter drop; }
 chain second { type filter hook output priority 0; udp dport 9 counter accept; }
}
"""
WORK = None


def run(*command, check=True, **options):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                          errors="replace", timeout=60, **options)
    if check and done.returncode:
        raise AssertionError(f"{' '.join(command)} -> {done.returncode}\n{done.stdout}")
    return done.stdout


def works(*command):
    return shutil.which(command[0]) is not None and subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def need(test, condition, what):
    if not condition:
        if STRICT:
            test.fail("missing: " + what)
        test.skipTest(what)


def wait_for(check, what, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.1)
    raise AssertionError("timed out waiting for " + what)


def port_open(port, host="127.0.0.1"):
    try:
        socket.create_connection((host, port), 0.5).close()
        return True
    except OSError:
        return False


def adb(*arguments, check=True):
    return run("adb", "-L", "tcp:localhost:%d" % ADB_PORT, *arguments, check=check, env=dict(os.environ, HOME=WORK))


def stop(process):
    if process and process.poll() is None:
        process.send_signal(signal.SIGCONT)
        process.terminate()
        process.wait(10)


def setUpModule():
    global WORK, SSHD
    if os.geteuid() != 0:
        raise unittest.SkipTest("needs root")
    WORK = tempfile.mkdtemp(prefix="net-verify-")
    run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", os.path.join(WORK, "host"))
    run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", os.path.join(WORK, "user"))
    os.makedirs("/run/sshd", exist_ok=True)
    SSHD = subprocess.Popen(
        ["/usr/sbin/sshd", "-D", "-e", "-f", "/dev/null", "-p", str(SSH_PORT), "-h", os.path.join(WORK, "host"),
         "-o", "ListenAddress=127.0.0.1", "-o", "StrictModes=no", "-o", "PasswordAuthentication=no",
         "-o", "PidFile=none", "-o", "AuthorizedKeysFile=" + os.path.join(WORK, "user.pub")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for(lambda: port_open(SSH_PORT), "sshd")


def tearDownModule():
    if WORK:
        stop(SSHD)
        adb("kill-server", check=False)
        shutil.rmtree(WORK, ignore_errors=True)


class BoardCase(unittest.TestCase):
    """One board per class: namespace, adbd, adb connection, gate and SSH tunnel."""

    number = 0
    tools = None  # None: this machine's programs. Otherwise a function that fills a folder used as /usr/bin and sbin.
    gate_config = ""
    processes = ()

    @classmethod
    def setUpClass(cls):
        cls.ns = "nv-board%d" % cls.number
        cls.host_if, cls.board_if = "nvh%d" % cls.number, "nvb%d" % cls.number
        net = "10.201.%d." % cls.number
        cls.address = net + "2"
        cls.serial = cls.address + ":5555"
        cls.processes = []
        run("ip", "netns", "del", cls.ns, check=False)
        run("ip", "link", "del", cls.host_if, check=False)
        run("ip", "netns", "add", cls.ns)
        run("ip", "link", "add", cls.host_if, "type", "veth", "peer", "name", cls.board_if)
        run("ip", "link", "set", cls.board_if, "netns", cls.ns)
        run("ip", "addr", "add", net + "1/24", "dev", cls.host_if)
        run("ip", "link", "set", cls.host_if, "up")
        cls.board("ip", "link", "set", "lo", "up")
        cls.board("ip", "addr", "add", cls.address + "/24", "dev", cls.board_if)
        cls.board("ip", "link", "set", cls.board_if, "up")
        try:
            cls.furnish()
            cls.start_all()
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        # Otherwise the adb server keeps trying to reach a board whose network is gone, and can stop answering.
        if port_open(ADB_PORT):
            adb("disconnect", cls.serial, check=False)
        for process in reversed(cls.processes):
            stop(process)
        run("ip", "netns", "del", cls.ns, check=False)
        run("ip", "link", "del", cls.host_if, check=False)

    @classmethod
    def furnish(cls):
        """Set up the made-up network."""

    @classmethod
    def board(cls, *command, check=True, **options):
        return run("ip", "netns", "exec", cls.ns, *command, check=check, **options)

    @classmethod
    def spawn(cls, *command):
        with open(os.path.join(WORK, "log%d" % len(cls.processes)), "wb") as out:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        cls.processes.append(process)
        return process

    @classmethod
    def start_all(cls):
        # The board's file system is read-only, so a read that wanted to leave a file behind would fail.
        steps = []
        if cls.tools:
            folder = os.path.join(WORK, "tools%d" % cls.number)
            os.mkdir(folder)
            cls.tools(folder)
            empty = os.path.join(WORK, "empty")
            os.makedirs(empty, exist_ok=True)
            places = {os.path.realpath(p) for p in ("/usr/bin", "/usr/sbin", "/bin", "/sbin")}
            steps += [f"mount --bind {empty} {p}" for p in ("/usr/local/bin", "/usr/local/sbin")]
        steps += ["mount --bind / /mnt", "mount -o remount,bind,ro /mnt", "mount --rbind /proc /mnt/proc",
                  "mount --rbind /sys /mnt/sys", "mount --rbind /dev /mnt/dev"]
        if cls.tools:
            steps += [f"mount --bind {empty} /mnt{p}" for p in ("/usr/local/bin", "/usr/local/sbin")]
            steps += [f"mount --bind {folder} /mnt{p}" for p in sorted(places)]
        steps += [f"exec chroot /mnt {ADBD}"]
        cls.adbd = cls.spawn("ip", "netns", "exec", cls.ns, "unshare", "-m", "/bin/sh", "-ec", "\n".join(steps))
        wait_for(lambda: port_open(5555, cls.address), "adbd")
        adb("start-server")
        wait_for(lambda: adb("connect", cls.serial, check=False).startswith(("connected", "already")), "adb connect")
        wait_for(lambda: cls.serial + "\tdevice" in adb("devices"), "the board in adb devices")
        config = os.path.join(WORK, "gate%d.conf" % cls.number)
        with open(config, "w", encoding="utf-8") as handle:
            handle.write(cls.gate_config)
        cls.gate = cls.spawn(sys.executable, "-I", TOOL, "gate", "--serial", cls.serial, "--port", str(GATE_PORT),
                             "--adb", "127.0.0.1:%d" % ADB_PORT, "--config", config)
        wait_for(lambda: port_open(GATE_PORT), "the gate")
        cls.open_tunnel()

    @classmethod
    def open_tunnel(cls):
        cls.sock = os.path.join(WORK, "board%d.sock" % cls.number)
        if os.path.exists(cls.sock):
            os.unlink(cls.sock)
        cls.tunnel = cls.spawn(
            "ssh", "-F", "/dev/null", "-i", os.path.join(WORK, "user"), "-p", str(SSH_PORT), "-N",
            "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "ExitOnForwardFailure=yes",
            "-R", "%s:127.0.0.1:%d" % (cls.sock, GATE_PORT), "root@127.0.0.1")
        wait_for(lambda: os.path.exists(cls.sock), "the tunnel")

    def read(self, *names):
        done = subprocess.run([sys.executable, "-I", TOOL, "read", "--gate", self.sock, *names],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", timeout=90)
        return done.returncode, done.stdout

    def raw(self, data):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(20)
            sock.connect(self.sock)
            sock.sendall(data)
            got = b""
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    return got.decode()
                got += chunk


def section(output, name):
    return re.search(r"(?ms)^## %s\n(.*?)(?=^## )" % name, output).group(1)


def without_counters(text):
    return re.sub(r"\[\d+:\d+\]|\b(packets|bytes|pkt|dropped|overlimits|requeues) \d+|\d+ (bytes|pkt)|\d+(b|p) |"
                  r"(?m:^#.*$)|\d+sec|^ +[\d ]+$", "", text, flags=re.M)


class FullBoard(BoardCase):
    number = 1

    @classmethod
    def add_link(cls, name):
        """A made-up interface: dummy, or one end of a veth pair on a kernel without dummy."""
        if works("ip", "netns", "exec", cls.ns, "ip", "link", "add", name, "type", "dummy"):
            cls.dummy = True
        else:
            cls.dummy = False
            cls.board("ip", "link", "add", name, "type", "veth", "peer", "name", "p-" + name[-11:])
            cls.board("ip", "link", "set", "p-" + name[-11:], "up")
        cls.board("ip", "link", "set", name, "up")

    @classmethod
    def furnish(cls):
        cls.add_link("modem0")
        cls.add_link("v4-modem0")
        cls.board("ip", "addr", "add", "192.0.0.4/29", "dev", "v4-modem0")
        cls.board("ip", "rule", "add", "fwmark", MARK, "lookup", "1002", "pref", "13000")
        cls.board("ip", "route", "add", "default", "dev", "v4-modem0", "table", "1002")
        cls.board("ip", "route", "add", "198.51.100.0/24", "dev", "modem0")
        cls.ipv6 = os.path.exists("/proc/net/if_inet6")
        if cls.ipv6:
            cls.board("ip", "-6", "addr", "add", "2001:db8:1::2/64", "dev", "modem0", "nodad")
            cls.board("ip", "-6", "rule", "add", "fwmark", MARK, "lookup", "1002", "pref", "13000")
            cls.board("ip", "-6", "route", "add", "default", "via", "2001:db8:1::1", "dev", "modem0", "table", "1002")
        cls.board("nft", "-f", "-", input=FIREWALL)
        cls.board("iptables", "-A", "OUTPUT", "-p", "udp", "--dport", "10", "-j", "DROP")
        cls.board("tc", "qdisc", "add", "dev", "modem0", "root", "handle", "1:", "htb", "default", "10")
        cls.board("tc", "class", "add", "dev", "modem0", "parent", "1:", "classid", "1:10", "htb", "rate", "10mbit")
        cls.filters = works("ip", "netns", "exec", cls.ns, "tc", "filter", "add", "dev", "modem0", "parent", "1:",
                            "matchall", "action", "ok")
        if cls.filters:
            cls.board("tc", "qdisc", "add", "dev", "modem0", "clsact")
            cls.board("tc", "filter", "add", "dev", "modem0", "ingress", "matchall", "action", "drop")

    def test_net_001_everything_set_up_is_shown(self):
        code, out = self.read("route", "rule", "nft", "iptables", "tc", "addr", "link")
        need(self, self.ipv6, "IPv6")
        self.assertEqual(code, 0, out)
        self.assertRegex(section(out, "route"), r"(?m)^default dev v4-modem0 table 1002 ")
        self.assertRegex(section(out, "route"), r"(?m)^default via 2001:db8:1::1 dev modem0 table 1002 ")
        self.assertIn("198.51.100.0/24 dev modem0", section(out, "route"))
        self.assertEqual(section(out, "rule").count("fwmark %s lookup 1002" % MARK), 2)
        self.assertIn("table inet made_up", section(out, "nft"))
        self.assertIn("-A OUTPUT -p udp -m udp --dport 10 -j DROP", section(out, "iptables"))
        self.assertIn("192.0.0.4/29", section(out, "addr"))
        self.assertIn("2001:db8:1::2/64", section(out, "addr"))
        self.assertRegex(section(out, "link"), r"(?m)^\d+: modem0")
        tc = section(out, "tc")
        self.assertIn("qdisc htb 1: dev modem0", tc)
        self.assertIn("class htb 1:10 root", tc)
        need(self, self.filters, "tc matchall")
        self.assertRegex(tc, r"(?s)\$ tc -s filter show dev modem0\n.*gact action pass")
        self.assertRegex(tc, r"(?s)\$ tc -s filter show dev modem0 ingress\n.*gact action drop")
        self.assertIn("$ tc -s filter show dev modem0 egress\n[empty]", tc)

    def test_net_002_missing_mark_rule_shows(self):
        before = self.read("rule")[1]
        self.board("ip", "rule", "del", "pref", "13000")
        try:
            after = self.read("rule")[1]
        finally:
            self.board("ip", "rule", "add", "fwmark", MARK, "lookup", "1002", "pref", "13000")
        lost = [line for line in before.splitlines() if line.startswith("13000:")]
        self.assertEqual(len(lost), 2 if self.ipv6 else 1)
        # Only the IPv4 rule goes; every other line stays as it was.
        self.assertEqual(after, before.replace(lost[0] + "\n", "", 1))

    def test_net_003_missing_clat_default_route_shows(self):
        before = self.read("route")[1].splitlines()
        self.board("ip", "route", "del", "default", "table", "1002")
        try:
            after = self.read("route")[1].splitlines()
        finally:
            self.board("ip", "route", "add", "default", "dev", "v4-modem0", "table", "1002")
        gone = [line for line in before if line not in after]
        self.assertEqual(len(gone), 1, gone)
        self.assertTrue(gone[0].startswith("default dev v4-modem0 table 1002"))

    def test_net_004_the_rule_that_drops_counts_up(self):
        def counters():
            text = section(self.read("nft")[1], "nft")
            return [int(n) for n in re.findall(r"udp dport 9 counter packets (\d+)", text)]
        before = counters()
        self.board(sys.executable, "-Ic", "import socket\ns = socket.socket(2, 2)\nfor _ in range(3):\n"
                   " try: s.sendto(b'x', ('198.51.100.7', 9))\n except OSError: pass")
        first, second = counters()
        self.assertEqual((first - before[0], second - before[1]), (3, 0))

    def test_net_007_without_root(self):
        need(self, shutil.which("setpriv"), "setpriv")
        with open(os.path.join(SCRIPTS, "net-state.sh"), encoding="utf-8") as handle:
            out = self.board("setpriv", "--reuid", "65534", "--regid", "65534", "--clear-groups", "sh", "-s", "--",
                             "nft", "iptables", "bpf", "route", "link", check=False, input=handle.read())
        self.assertIn("## end rc=1\n", out)
        self.assertEqual(section(out, "nft"), "$ nft list ruleset\n[denied]\n")
        self.assertIn("$ iptables-save -c\n[denied]\n", out)
        self.assertIn("default dev v4-modem0 table 1002", section(out, "route"))
        need(self, shutil.which("bpftool"), "bpftool")
        self.assertIn("$ bpftool net show\n[denied]\n", section(out, "bpf"))

    def test_net_009_nothing_but_names_reaches_the_board(self):
        marker = os.path.join(WORK, "touched")
        for name in ("rule;touch %s", "$(touch %s)", "rule|touch %s", "rule\ntouch %s", "-c touch %s", "`touch %s`"):
            with self.subTest(name=name):
                out = self.raw((name % marker).encode() + b"\n")
                self.assertTrue(out.endswith("\n## end rc=64\n"), out)
        self.assertEqual(self.read("reboot")[0], 64)
        self.assertFalse(os.path.exists(marker))

    def test_net_010_adb_does_not_work_through_the_gate(self):
        done = subprocess.run(["adb", "-L", "localfilesystem:" + self.sock, "-s", self.serial, "shell", "echo", "IN"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30,
                              env=dict(os.environ, HOME=WORK))
        self.assertNotEqual(done.returncode, 0)
        self.assertNotRegex(done.stdout, rb"(?m)^IN$")

    def test_net_011_reading_changes_nothing(self):
        def state():
            commands = ("ip addr", "ip route show table all", "ip -6 route show table all", "ip rule", "ip -6 rule",
                        "nft list ruleset", "tc qdisc", "tc filter show dev modem0", "iptables-save", "ip6tables-save")
            text = "\n".join(self.board(*c.split(), check=False) for c in commands)
            return without_counters(text)

        def files():
            return {os.path.join(d, f) for top in ("/run", "/dev/shm") for d, _, fs in os.walk(top) for f in fs
                    if "systemd" not in d}
        self.read("all")  # loads whatever kernel modules reading needs
        before, files_before = state(), files()
        for part in ("lookup 1002", "192.0.0.4", "table inet made_up", "htb 1:", "--dport 10 -j DROP"):
            self.assertIn(part, before)
        code, out = self.read("all")
        self.assertIn(code, (0, 1), out)
        self.assertEqual(state(), before)
        self.assertEqual({f for f in files() - files_before if "net" in f or "tables" in f or "adb" in f}, set())

    def test_net_013_tunnel_lost_while_reading(self):
        os.kill(self.adbd.pid, signal.SIGSTOP)
        try:
            reader = subprocess.Popen([sys.executable, "-I", TOOL, "read", "--gate", self.sock, "all"],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            time.sleep(1.5)
            self.assertIsNone(reader.poll())
            stop(self.tunnel)
            reader.communicate(timeout=20)
        finally:
            os.kill(self.adbd.pid, signal.SIGCONT)
        self.assertEqual(reader.returncode, 70)
        type(self).open_tunnel()
        self.assertEqual(self.read("rule")[0], 0 if self.ipv6 else 1)

    def test_net_014_board_gone_then_adb_server_gone(self):
        adb("disconnect", self.serial)
        try:
            code, out = self.read("rule")
            self.assertEqual(code, 69, out)
            self.assertIn("not found", out)
            adb("kill-server")
            wait_for(lambda: not port_open(ADB_PORT), "the adb server to stop")
            code, out = self.read("rule")
            self.assertEqual(code, 69, out)
            self.assertFalse(port_open(ADB_PORT), "the gate started an adb server")
        finally:
            adb("start-server")
            adb("connect", self.serial)
            wait_for(lambda: self.serial + "\tdevice" in adb("devices"), "the board to come back")

    def test_net_018_rmnet_mux_id(self):
        works("modprobe", "rmnet")
        made = self.dummy and works("ip", "netns", "exec", self.ns, "ip", "link", "add", "link", "v4-modem0",
                                    "name", "rmnet_data3", "type", "rmnet", "mux_id", "4")
        need(self, made, "rmnet on a dummy interface")
        try:
            code, out = self.read("rmnet")
        finally:
            self.board("ip", "link", "del", "rmnet_data3")
        self.assertEqual(code, 0, out)
        self.assertRegex(section(out, "rmnet"), r"(?s)rmnet_data3@v4-modem0.*rmnet mux_id 4 ")

    def test_clat_and_bpf(self):
        code, out = self.read("clat")
        self.assertEqual(code, 0, out)
        self.assertIn("$ ip addr show dev v4-modem0", out)
        self.assertIn("clatd: not running", out)
        need(self, shutil.which("bpftool"), "bpftool")
        code, out = self.read("bpf")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^xdp:$")


class MaskedBoard(BoardCase):
    """mask=on. The "public" addresses are from the benchmark range 198.18.0.0/15 and the documentation range 3fff::/20."""

    number = 4
    gate_config = "mask=on\n"
    MAC = "0c:5b:8f:27:9a:64"

    @classmethod
    def furnish(cls):
        cls.made = set()

        def attempt(what, *command, **options):
            """Set one thing up; a kernel without it is noted, and CI fails on that in the test."""
            done = subprocess.run(["ip", "netns", "exec", cls.ns, *command], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, encoding="utf-8", timeout=60, **options)
            if done.returncode == 0:
                cls.made.add(what)
            else:
                print("not set up:", what, done.stdout.strip(), file=sys.stderr)
        cls.board("ip", "link", "add", "modem0", "type", "veth", "peer", "name", "enx0c5b8f279a64")
        cls.board("ip", "link", "set", "modem0", "address", cls.MAC, "up")
        cls.board("ip", "link", "set", "enx0c5b8f279a64", "up")
        cls.board("ip", "addr", "add", "198.19.200.6/30", "dev", "modem0")
        cls.board("ip", "route", "add", "default", "via", "198.19.200.5", "dev", "modem0", "table", "1002")
        cls.board("ip", "route", "add", "198.19.0.0/16", "dev", "modem0")
        cls.board("ip", "rule", "add", "from", "198.19.200.6", "lookup", "1002", "pref", "13000")
        cls.board("iptables", "-A", "OUTPUT", "-d", "198.19.201.9", "-j", "DROP")
        cls.board("iptables", "-A", "INPUT", "-m", "mac", "--mac-source", cls.MAC, "-j", "DROP")
        attempt("iptables u32", "iptables", "-A", "OUTPUT", "-m", "u32", "--u32", "12&0xffffffff=0xc613c807", "-j", "DROP")
        cls.board("nft", "-f", "-", input="""table ip made_up {
 set some { type ipv4_addr; flags interval; elements = { 198.19.202.1-198.19.202.9, 198.19.203.0/24 }; }
 chain first { type filter hook output priority 0;
  ip saddr @some counter drop
  @th,64,32 0xc613c807 counter drop
 }
 chain second { type filter hook input priority 0; ether saddr 0c:5b:8f:27:9a:64 counter drop; }
}
""")
        if os.path.exists("/proc/net/if_inet6"):
            attempt("IPv6", "ip", "-6", "addr", "add", "3fff:fa5:1:2:e5b:8fff:fe27:9a64/64", "dev", "modem0", "nodad")
            attempt("IPv6 route", "ip", "-6", "route", "add", "3fff:fa5:64::/96", "via", "3fff:fa5:1:2::1", "dev", "modem0")
            attempt("NAT64", "ip", "-6", "route", "add", "64:ff9b::198.19.200.7", "dev", "modem0")
        attempt("bridge", "ip", "link", "add", "br0", "address", cls.MAC, "type", "bridge")
        attempt("tunnel", "ip", "link", "add", "gre9", "type", "gre", "local", "198.19.200.6", "remote", "198.19.201.9")
        attempt("tc", "tc", "qdisc", "add", "dev", "modem0", "root", "handle", "1:", "prio")
        add = ("tc", "filter", "add", "dev", "modem0", "parent", "1:", "protocol")
        attempt("tc u32", *add, "ip", "prio", "1", "u32", "match", "ip", "dst", "198.19.201.9/32", "flowid", "1:1")
        attempt("tc u32 IPv6", *add, "ipv6", "prio", "2", "u32", "match", "ip6", "dst", "3fff:fa5::1/128", "flowid", "1:1")
        attempt("tc flower", *add, "ip", "prio", "3", "flower", "dst_mac", cls.MAC, "dst_ip", "198.19.0.0/16",
                "action", "pedit", "ex", "munge", "ip", "dst", "set", "198.19.201.9")

    def test_net_017_nothing_public_is_left(self):
        plain = "\n".join(self.board(*command.split(), check=False) for command in (
            "ip -d link", "ip addr", "ip route show table all", "ip -6 route show table all", "nft list ruleset",
            "iptables-save", "tc filter show dev modem0"))
        public = ("198.19.", "3fff:fa5", "c613", "3fff0fa5", "5b:8f", "5b8f", "e5b:8fff", "9a64")
        # What was set up is there in plain, each in its own notation.
        for what, text in (("IPv6", "3fff:fa5"), ("IPv6", "e5b:8fff"), ("NAT64", "64:ff9b::c613:c807"), ("tc u32", "match c613c909/"),
                           ("tc u32 IPv6", "match 3fff0fa5/"), ("tc flower", "val c613c909"), ("iptables u32", "0xc613c807")):
            if what in self.made:
                self.assertIn(text, plain)
        for text in ("198.19.", "@th,64,32 0xc613c807", "0c:5b:8f:27:9a:64", "enx0c5b8f279a64"):
            self.assertIn(text, plain)
        code, out = self.read("all")
        self.assertIn(code, (0, 1), out)
        self.assertTrue(out.startswith("[masked] "), out[:200])
        self.assertRegex(out, r"## end rc=\d\n$")
        for text in public:
            self.assertNotIn(text, out)
        macs = {mac for mac in re.findall(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", plain) if not int(mac[:2], 16) & 1}
        self.assertGreater(len(macs), 2)
        for mac in macs - {"00:00:00:00:00:00"}:
            self.assertNotIn(mac, out)
        for what in ("iptables u32", "IPv6", "IPv6 route", "NAT64", "bridge", "tunnel", "tc", "tc u32", "tc u32 IPv6", "tc flower"):
            with self.subTest(what=what):
                need(self, what in self.made, what)

    def test_net_017_the_path_can_still_be_followed(self):
        code, out = self.read("addr", "rule", "route", "nft")
        self.assertIn(code, (0, 1), out)
        own = re.search(r"inet (\S+)\.6/30 .*modem0", section(out, "addr")).group(1)
        self.assertIn("from %s.6 lookup 1002" % own, section(out, "rule"))
        self.assertIn("default via %s.5 dev modem0 table 1002" % own, section(out, "route"))
        self.assertRegex(section(out, "route"), r"(?m)^masked-net-1/16 dev modem0")
        self.assertIn(self.address, section(out, "addr"))  # private
        self.assertEqual(self.read("addr")[1].count(own), section(out, "addr").count(own))


class EmptyBoard(BoardCase):
    """Net tools without nft and bpftool, and no rule set up."""

    number = 2

    @staticmethod
    def tools(folder):
        for name in ("sh", "ip", "tc", "iptables-save", "ip6tables-save", "cat", "sed", "wc", "ls", "timeout", "true",
                     "uname", "env"):
            shutil.copy(os.path.realpath(shutil.which(name)), os.path.join(folder, name))

    def test_net_005_missing_tools_and_the_rest_goes_on(self):
        code, out = self.read("nft", "bpf", "addr", "version")
        self.assertEqual(code, 1, out)
        self.assertEqual(section(out, "nft"), "$ nft list ruleset\n[missing] nft\n")
        self.assertEqual(section(out, "bpf"), "$ bpftool net show\n[missing] bpftool\n")
        self.assertIn(self.address, section(out, "addr"))
        self.assertIn("iproute2", section(out, "version"))

    def test_net_008_empty_is_told_apart_from_missing(self):
        code, out = self.read("rmnet", "tc")
        self.assertEqual(code, 0, out)
        self.assertEqual(section(out, "rmnet"), "$ ip -d link show type rmnet\n[empty]\n")
        self.assertRegex(section(out, "tc"), r"(?m)^\[empty\] tc filter on: .*%s" % self.board_if)
        with_nft = self.board("sh", os.path.join(SCRIPTS, "net-state.sh"), "nft")
        self.assertEqual(with_nft, "## nft\n$ nft list ruleset\n[empty]\n## end rc=0\n")


class BusyBoxBoard(BoardCase):
    """Nothing but BusyBox, its sh included."""

    number = 3

    @staticmethod
    def tools(folder):
        busybox = shutil.which("busybox")
        shutil.copy(busybox, os.path.join(folder, "busybox"))
        for name in run(busybox, "--list").split():
            if name != "busybox":
                os.symlink("busybox", os.path.join(folder, name))

    def test_net_006_basic_reading(self):
        self.assertIn("BusyBox", adb("-s", self.serial, "shell", "ip 2>&1; true"))
        code, out = self.read("all")
        self.assertEqual(code, 1, out)
        self.assertIn("$ ip link show\n[basic]\n", section(out, "link"))
        self.assertIn(self.address, section(out, "addr"))
        self.assertIn("from all lookup main", section(out, "rule"))
        self.assertIn("[basic]\n[empty]\n", section(out, "rmnet"))
        self.assertIn("$ tc qdisc show\n[basic]\n", section(out, "tc"))
        self.assertIn("[missing] nft", section(out, "nft"))
        self.assertIn("BusyBox", section(out, "version"))
        for script_text in ("read_link", "/bin/sh", "NET_STATE_", "built-in shell"):
            self.assertNotIn(script_text, out)


if __name__ == "__main__":
    unittest.main()
