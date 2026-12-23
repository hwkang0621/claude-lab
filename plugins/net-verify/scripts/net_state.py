#!/usr/bin/env python3
"""Read a board's network state over adb without giving anyone a shell on it (SPEC-005).

  net_state.py gate --serial <adb serial> [--port 5038]   on the PC that holds the board
  net_state.py read <name>...                             where Claude Code runs

The gate takes one line of names, checks it against a fixed list and only then runs net-state.sh on the board.
It listens on this PC only; an SSH tunnel opened from the PC carries that port to the other machine. The adb port
itself is never handed over. Python 3.8 or newer, standard library only, Linux and Windows.
"""
import argparse
import hashlib
import ipaddress
import os
import re
import socket
import sys
import time

NAMES = ("version", "link", "addr", "route", "rule", "rmnet", "tc", "nft", "iptables", "clat", "bpf", "all", "help")
EXIT_NAME, EXIT_UNREACHED, EXIT_CUT = 64, 69, 70
END = re.compile(rb"## end rc=(\d{1,3})")
MAX_REQUEST = 256
REQUEST_TIMEOUT = 5
RUN_TIMEOUT = 60
CONNECT_TIMEOUT = 5
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "net-state.sh")
DEFAULT_GATE = os.path.join("~", ".net-state", "board.sock")

DEFAULTS = {"serial": "", "clat_ifaces": "v4-* clat*", "clat_procs": "clatd tayga", "bpf_maps": "", "mask": "off"}
# One pattern per word of the value. None of them allows a quote, a space or anything a shell would act on
# inside single quotes, which is how the values reach the board.
WORDS = {
    "serial": re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*"),
    "clat_ifaces": re.compile(r"[A-Za-z0-9_.@:*?-]+"),
    "clat_procs": re.compile(r"[A-Za-z0-9_.-]+"),
    "bpf_maps": re.compile(r"/sys/fs/bpf/[A-Za-z0-9_./-]+"),
    "mask": re.compile(r"on|off"),
}


class ConfigError(Exception):
    pass


class Unreached(Exception):
    """The adb server or the board could not be reached."""


class Cut(Exception):
    """The board stopped before the end mark."""


# ---------------------------------------------------------------- settings

def check_value(key, value):
    words = value.split()
    if key in ("serial", "mask") and len(words) > 1:
        raise ConfigError(f"{key} takes one value")
    for word in words:
        if not WORDS[key].fullmatch(word) or (key == "bpf_maps" and ".." in word):
            raise ConfigError(f"{key}: value not allowed: {word!r}")
    return " ".join(words)


def parse_config(text):
    """name=value lines. Nothing here is ever run; an unknown name or a strange value is an error."""
    settings, seen = dict(DEFAULTS), set()
    for number, line in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, equals, value = line.partition("=")
        key = key.strip()
        try:
            if not equals or key not in DEFAULTS:
                raise ConfigError(f"unknown setting: {key!r}")
            if key in seen:
                raise ConfigError(f"{key} is set twice")
            seen.add(key)
            settings[key] = check_value(key, value)
        except ConfigError as error:
            raise ConfigError(f"line {number}: {error}") from None
    return settings


def board_script(settings, script):
    """The bytes the board's shell reads: the checked settings, then net-state.sh."""
    head = "".join(f"NET_STATE_{key.upper()}='{settings[key]}'\n" for key in ("clat_ifaces", "clat_procs", "bpf_maps"))
    # A Windows checkout may have turned the script's line ends into CRLF, which sh does not take.
    return head.encode("ascii") + script.replace(b"\r\n", b"\n")


# ---------------------------------------------------------------- mask=on: made-up addresses

MASK_NOTE = b"[masked] public addresses and MACs below are made up; one address always gets the same value\n"
# Everything else in IPv4 is treated as public. 64:ff9b::/96 and the like are kept by IPv6 staying outside 2000::/3.
KEPT_IPV4 = [ipaddress.IPv4Network(net) for net in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/29",
    "192.168.0.0/16", "224.0.0.0/3")]
# Where made-up IPv4 addresses come from, a /24 at a time: the three documentation networks, then 198.18.0.0/15,
# which is set aside for benchmarks. None of them is in use on the internet.
FAKE_IPV4 = [0xC0000200, 0xC6336400, 0xCB007100] + [0xC6120000 + (n << 8) for n in range(512)]
# Upper halves of IPv6 addresses whose last 32 bits may be an IPv4 address: ::, fe80:: (tunnels) and 64:ff9b::
IPV4_INSIDE = (0, 0xFE80 << 48, 0x0064FF9B << 32)

IPV4 = r"\d{1,3}(?:\.\d{1,3}){3}"
ADDRESS = re.compile(
    rf"(?P<v4>(?<![\d.]){IPV4}(?![\d]|\.\d))(?:/(?P<bits4>{IPV4}|\d{{1,2}})(?![\d.]))?"
    rf"|(?P<colons>(?<![0-9a-f:])(?:[0-9a-f:]*:{IPV4}(?![\d]|\.\d)|[0-9a-f]*:[0-9a-f:]*:[0-9a-f]*))"
    r"(?:/(?P<bits6>\d{1,3})(?![0-9a-f:]))?"
    r"|(?P<dashes>\b[0-9a-f]{2}(?:-[0-9a-f]{2}){5}\b)"
    r"|(?P<named>(?<![0-9a-z])(?:en|wl|ww|sl|ib)x)(?P<hex>[0-9a-f]{12})(?![0-9a-z])", re.ASCII | re.IGNORECASE)
MAC = re.compile(r"[0-9a-f]{1,2}(?::[0-9a-f]{1,2}){5}", re.IGNORECASE)
LONG_HARDWARE = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){6,}", re.IGNORECASE)
NETMASK = re.compile(r"/[0f8ce:]+", re.IGNORECASE)
# Addresses written as bare numbers. The value is left out, because its meaning depends on the rule around it.
U32_MATCH = re.compile(r"\bmatch ([0-9a-f]{8})/([0-9a-f]{8}) at (\d+)")
BARE_NUMBERS = [
    (re.compile(r"\bval [0-9a-f]{8} mask"), "val xxxxxxxx mask"),                              # tc pedit
    (re.compile(r"(--(?:u32|hex-string|bytecode)) (\"[^\"]*\"|\S+)"), r"\1 [masked]"),         # iptables
    (re.compile(r"\b(portid|switchid) [0-9a-f]+"), r"\1 [masked]"),                            # ip -d link
]
RAW_PAYLOAD = re.compile(r"@\w+,\d+,\d+ .*")  # nft; its values are hex numbers of any field


class Mask:
    """Replaces public addresses and MACs. One gate keeps one Mask, so a value stays the same until it stops.

    Networks survive: an address inside a network is still inside it after masking, for prefixes from /24 (IPv4) and
    /32 (IPv6) on. Shorter ones become masked-net-N, because made-up networks that large do not exist.
    """

    def __init__(self, key=None):
        self.key = key or os.urandom(16)
        self.seen = {}

    def _number(self, kind, value):
        """0 for the first value of its kind, 1 for the next, and always the same for the same value."""
        known = self.seen.setdefault(kind, {})
        return known.setdefault(value, len(known))

    def mac(self, value):
        """value and result are 48-bit numbers. Zero, broadcast and multicast name no device and stay."""
        if value == 0 or value >> 40 & 1:
            return value
        number = self._number("mac", value)
        # 00:00:5e:00:53:xx is the documentation range; past it, locally administered addresses.
        return 0x00005E005300 + number if number < 256 else 0x02005E000000 + number

    def ipv4(self, value, bits=32):
        """The made-up address, or text when there is none to give."""
        if bits < 8 or any(ipaddress.IPv4Address(value) in net for net in KEPT_IPV4):
            return value
        if bits < 24:
            return "masked-net-%d" % (self._number("net", (4, value, bits)) + 1)
        block = self._number("ipv4", value >> 8)
        # The last byte stays, so gateways, broadcast addresses and ranges still look like what they are.
        return FAKE_IPV4[block] | value & 0xFF if block < len(FAKE_IPV4) else "masked-address"

    def _scramble(self, value, start, end):
        """Flip bits start..end so that equal beginnings stay equal. Leading zeros stay, so ::1 is still ::1."""
        result, started = 0, False
        for bit in range(start, end):
            real = value >> 127 - bit & 1
            flip = 0
            if started:
                before = bit.to_bytes(1, "big") + (value >> 128 - bit).to_bytes(16, "big")
                flip = hashlib.blake2b(before, key=self.key, digest_size=1).digest()[0] & 1
            started = started or bool(real)
            result |= (real ^ flip) << 127 - bit
        return result

    def ipv6(self, value, bits=128):
        if value >> 125 != 1:  # outside 2000::/3: not public, but a MAC or an IPv4 address may be inside
            return self._ipv6_inside(value, bits)
        if bits <= 12:
            return value
        if bits < 32:
            return "masked-net-%d" % (self._number("net", (6, value, bits)) + 1)
        known = self.seen.setdefault("ipv6", {})
        if value not in known:
            block = self._number("ipv6 block", value >> 96)
            if block >= 0x1000:
                return "masked-address"
            head = 0x20010DB8 if block == 0 else 0x3FFF0000 + block
            known[value] = head << 96 | self._scramble(value, 32, 64) | self._scramble(value, 64, 128)
        host = (1 << 128 - bits) - 1
        return known[value] & ~host if value & host == 0 else known[value]

    def _ipv6_inside(self, value, bits):
        if value >> 24 & 0xFFFF == 0xFFFE:
            # fe80::...ff:fe...: the interface's MAC with one bit flipped
            mac = self.mac((value >> 40 & 0xFFFFFF ^ 0x020000) << 24 | value & 0xFFFFFF)
            return value >> 64 << 64 | (mac >> 24 ^ 0x020000) << 40 | 0xFFFE << 24 | mac & 0xFFFFFF
        high, middle = value >> 64, value >> 32 & 0xFFFFFFFF
        if high in IPV4_INSIDE and middle in (0, 0xFFFF, 0x5EFE, 0x02005EFE) or high >> 16 == 0x0064FF9B0001:
            inside = self.ipv4(value & 0xFFFFFFFF, max(bits - 96, 0))
            return inside if isinstance(inside, str) else value >> 32 << 32 | inside
        return value

    # ---- text

    def _mac_text(self, text, mark=":"):
        value = int("".join(part.zfill(2) for part in text.split(mark)), 16)
        masked = self.mac(value)
        return text if masked == value else mark.join("%02x" % byte for byte in masked.to_bytes(6, "big"))

    def _replace(self, match):
        text = match.group()
        if match["v4"]:
            parts, bits = [int(part) for part in match["v4"].split(".")], match["bits4"]
            if max(parts) > 255:
                return text
            if bits and "." in bits:  # a netmask with holes in it
                ones = "".join(f"{int(part):08b}" for part in bits.split(".")).rstrip("0")
                length = len(ones) if "0" not in ones else 8
            else:
                length = int(bits or 32)
            value = int.from_bytes(bytes(parts), "big")
            masked = self.ipv4(value, length)
            if masked == value:
                return text
            shown = masked if isinstance(masked, str) else str(ipaddress.IPv4Address(masked))
            return shown + ("/" + bits if bits else "")
        if match["dashes"]:
            return self._mac_text(text, "-")
        if match["named"]:
            return match["named"] + "%012x" % self.mac(int(match["hex"], 16))
        return self._colons(match)

    def _colons(self, match):
        """IPv6 addresses and MACs; also counters, handles and times, which are left alone."""
        text, token = match.group(), match["colons"]
        if match.start() and NETMASK.fullmatch(match.string, match.start() - 1, match.end()):
            return text
        start = 1 if token.startswith(":") and not token.startswith("::") else 0
        end = len(token) - (1 if token.endswith(":") and not token.endswith("::") else 0)
        before, core, after = token[:start], token[start:end], token[end:]
        tail = after + (("/" + match["bits6"]) if match["bits6"] else "")
        if MAC.fullmatch(core):
            return before + self._mac_text(core) + tail
        if LONG_HARDWARE.fullmatch(core):
            return before + re.sub(r"[0-9a-fA-F]", "x", core) + tail
        try:
            value = int(ipaddress.IPv6Address(core))
        except ValueError:
            if core.count(":") > 5:
                return before + "[masked]" + tail
            return re.sub(IPV4, lambda part: ADDRESS.sub(self._replace, part.group()), text)
        masked = self.ipv6(value, min(int(match["bits6"] or 128), 128))
        if masked == value:
            return text
        return before + (masked if isinstance(masked, str) else str(ipaddress.IPv6Address(masked))) + tail

    def _u32(self, match, protocol):
        """tc u32 shows a packet's words in hex. IPv4 has its addresses at 12 and 16, IPv6 from 8 to 39."""
        value, netmask, place = int(match[1], 16), int(match[2], 16), int(match[3])
        if netmask == 0 or not 8 <= place < 40 or (protocol == "ip" and place not in (12, 16)):
            return match.group()
        if protocol == "ip":
            ones = f"{netmask:032b}".rstrip("0")
            masked = self.ipv4(value, len(ones) if "0" not in ones else 8)
            if not isinstance(masked, str):
                return "match %08x/%s at %d" % (masked & netmask, match[2], place)
        return "match xxxxxxxx/%s at %d" % (match[2], place)

    def line(self, text, protocol=""):
        text = U32_MATCH.sub(lambda match: self._u32(match, protocol), text)
        for pattern, instead in BARE_NUMBERS:
            text = pattern.sub(instead, text)
        text = RAW_PAYLOAD.sub(lambda match: re.sub("0x[0-9a-f]{5,}", "[masked]", match.group()), text)
        return ADDRESS.sub(self._replace, text)

    def sender(self, send):
        """A send() that masks. It takes whole lines, one answer long."""
        section, protocol, dump, hidden = "", "", False, 0

        def masked(data):
            nonlocal section, protocol, dump, hidden
            text = data.decode("latin-1")
            if text.startswith(("## ", "$ ", "[gate]")):
                if hidden:
                    send(b"[masked %d lines]\n" % hidden)
                # A map's contents are raw bytes in an order only its program knows, so none of it is shown.
                dump, hidden, protocol = text.startswith("$ bpftool map dump "), 0, ""
                section = text.strip() if text.startswith("## ") else section
            elif dump and not re.match(r"\[(empty|missing|denied|failed|truncated)\b|Found \d+ element", text):
                hidden += 1
                return
            found = re.search(r"\bprotocol (\w+)", text)
            protocol = found[1] if found else protocol
            # Version numbers can look like addresses.
            send(data if section == "## version" else self.line(text, protocol).encode("latin-1"))
        return masked


# ---------------------------------------------------------------- requests

def parse_request(data):
    """Names from one request line, or None. The line has to match the list exactly; nothing is cleaned up."""
    if len(data) > MAX_REQUEST or not data.endswith(b"\n"):
        return None
    try:
        names = data[:-1].decode("ascii").split(" ")
    except UnicodeDecodeError:
        return None
    return names if all(name in NAMES for name in names) else None


def open_socket(where, timeout):
    """Connect to "host:port" or to the path of a Unix socket."""
    host, colon, port = where.rpartition(":")
    if colon and port.isdigit() and "/" not in where:
        return socket.create_connection((host or "127.0.0.1", int(port)), timeout)
    if not hasattr(socket, "AF_UNIX"):
        raise OSError(f"this Python has no Unix sockets, give host:port instead of {where}")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect(where)
    except OSError:
        sock.close()
        raise
    return sock


# ---------------------------------------------------------------- board side: the adb server's own protocol

class Board:
    """One board behind an adb server.

    It talks to the adb server itself instead of calling the adb program: that program kills a server of another
    version and starts one when none runs, and this tool must do neither.
    """

    def __init__(self, serial, script, adb="127.0.0.1:5037", timeout=RUN_TIMEOUT):
        self.serial, self.script, self.adb, self.timeout = serial, script, adb, timeout

    @staticmethod
    def _exactly(sock, count):
        data = b""
        while len(data) < count:
            chunk = sock.recv(count - len(data))
            if not chunk:
                raise Unreached("the adb server closed the connection")
            data += chunk
        return data

    def _ask(self, sock, service):
        sock.sendall(b"%04x" % len(service) + service)
        answer = self._exactly(sock, 4)
        if answer == b"OKAY":
            return
        reason = "unexpected answer from the adb server"
        if answer == b"FAIL":
            try:
                reason = self._exactly(sock, int(self._exactly(sock, 4), 16)).decode("utf-8", "replace")
            except (ValueError, Unreached):
                reason = "the adb server refused"
        raise Unreached(reason)

    def run(self, names):
        """Yield the board's output as bytes. names must already be checked."""
        deadline = time.monotonic() + self.timeout
        try:
            sock = open_socket(self.adb, CONNECT_TIMEOUT)
        except OSError as error:
            raise Unreached(f"no adb server at {self.adb} ({error}); start it with: adb start-server") from None
        with sock:
            started = False
            try:
                self._ask(sock, b"host:transport:" + self.serial.encode("ascii"))
                # exec: has no exit code on any adbd, so old and new ones behave the same; the end mark carries it.
                # "| cat" keeps BusyBox sh from starting an interactive shell on the terminal adbd may give it.
                self._ask(sock, b"exec:sh -s -- " + " ".join(names).encode("ascii") + b" | cat")
                started = True
                sock.sendall(self.script)
                while True:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise Cut(f"stopped after {self.timeout} seconds")
                    sock.settimeout(left)
                    chunk = sock.recv(65536)
                    if not chunk:
                        return
                    yield chunk
            except socket.timeout:
                raise (Cut if started else Unreached)("the board did not answer in time") from None
            except OSError as error:
                raise (Cut if started else Unreached)(f"connection to the board lost ({error})") from None


def clean(line):
    """Board text without the control characters that could redraw a terminal."""
    return re.sub(rb"[\x00-\x08\x0b-\x1f\x7f]", b"?", line.replace(b"\r", b""))


def answer(data, board, send, mask=None):
    """Handle one request; returns the exit code sent, or EXIT_CUT when no end mark was sent."""
    names = parse_request(data)
    if names is None:
        send(b"[gate] name not allowed; names: " + " ".join(NAMES).encode("ascii") + b"\n## end rc=%d\n" % EXIT_NAME)
        return EXIT_NAME
    if mask:
        send(MASK_NOTE)
        send = mask.sender(send)
    tail, last = b"", b""
    try:
        for chunk in board.run(names):
            lines = (tail + chunk).split(b"\n")
            tail = lines.pop()
            for line in lines:
                # Hold each line back until the next one, so only the very last can pass as the end mark.
                if last:
                    send(last)
                last = clean(line) + b"\n"
        # Half an address is not recognized as one, so with a mask an unfinished line is dropped.
        if tail and (not mask or END.fullmatch(clean(tail).strip())):
            if last:
                send(last)
            last = clean(tail) + b"\n"
    except Unreached as error:
        send(b"[gate] " + clean(str(error).encode("utf-8")) + b"\n## end rc=%d\n" % EXIT_UNREACHED)
        return EXIT_UNREACHED
    except Cut as error:
        if last and not END.fullmatch(last.strip()):
            send(last)
        send(b"[gate] output cut off: " + clean(str(error).encode("utf-8")) + b"\n")
        return EXIT_CUT
    end = END.fullmatch(last.strip())
    if last:
        send(last)
    if not end:
        send(b"[gate] output cut off: the board stopped before the end mark\n")
        return EXIT_CUT
    return int(end.group(1))


def receive_request(conn):
    """Read up to the first newline, no more than one byte past the limit."""
    data = b""
    while b"\n" not in data and len(data) <= MAX_REQUEST:
        chunk = conn.recv(MAX_REQUEST + 1 - len(data))
        if not chunk:
            break
        data += chunk
    return data


def listen(port, path):
    if path:
        if not hasattr(socket, "AF_UNIX"):
            raise OSError("this Python has no Unix sockets, use --port")
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            server.bind(path)
        finally:
            os.umask(old)
    else:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # On Windows SO_REUSEADDR would let another program take the port over.
            server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", port))
    server.listen(4)
    return server


def log(text):
    print(time.strftime("%H:%M:%S"), text, file=sys.stderr, flush=True)


def serve(server, board, mask=None):
    """One request at a time, for ever."""
    while True:
        conn, _ = server.accept()
        with conn:
            data = b""
            try:
                conn.settimeout(REQUEST_TIMEOUT)
                data = receive_request(conn)
                conn.settimeout(board.timeout)
                code = answer(data, board, conn.sendall, mask)
                log(f"{data[:60]!r} -> {code}")
            except OSError as error:
                log(f"{data[:60]!r} -> the reader went away ({error})")


def command_gate(args):
    try:
        text = ""
        if args.config:
            with open(args.config, encoding="utf-8") as handle:
                text = handle.read()
        settings = parse_config(text)
        serial = check_value("serial", args.serial) if args.serial else settings["serial"]
        if not serial:
            raise ConfigError("name the board: --serial, or serial= in the config file (see: adb devices)")
        with open(SCRIPT, "rb") as handle:
            script = board_script(settings, handle.read())
    except (OSError, UnicodeDecodeError, ConfigError) as error:
        print(f"net_state.py gate: {error}", file=sys.stderr)
        return 2
    try:
        server = listen(args.port, args.socket)
    except OSError as error:
        print(f"net_state.py gate: cannot listen on {args.socket or args.port}: {error}", file=sys.stderr)
        return 2
    log(f"board {serial}, listening on {args.socket or '127.0.0.1:%d' % args.port}"
        f"{', masking addresses' if settings['mask'] == 'on' else ''}; stop with Ctrl+C")
    try:
        serve(server, Board(serial, script, args.adb), Mask() if settings["mask"] == "on" else None)
    except KeyboardInterrupt:
        return 0
    finally:
        server.close()
        if args.socket and os.path.exists(args.socket):
            os.unlink(args.socket)


# ---------------------------------------------------------------- reader side

def command_read(args):
    where = os.path.expanduser(args.gate)
    request = " ".join(args.names).encode("utf-8", "replace") + b"\n"
    if parse_request(request) != args.names:
        print("name not allowed; names: " + " ".join(NAMES), file=sys.stderr)
        return EXIT_NAME
    try:
        sock = open_socket(where, CONNECT_TIMEOUT)
    except OSError as error:
        print(f"no gate at {where} ({error}). Is the gate running, and the SSH tunnel to it open? "
              "A socket file left by an old tunnel has to be removed before a new one can open.", file=sys.stderr)
        return EXIT_UNREACHED
    tail = b""
    with sock:
        try:
            sock.settimeout(RUN_TIMEOUT + 15)
            sock.sendall(request)
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                tail = (tail + chunk)[-200:]
                sys.stdout.buffer.write(chunk)
        except OSError as error:
            print(f"connection to the gate lost ({error})", file=sys.stderr)
            tail = b""
    sys.stdout.buffer.flush()
    end = END.fullmatch(tail.rstrip(b"\n").rpartition(b"\n")[2]) if tail.endswith(b"\n") else None
    if not end:
        print("output cut off: do not trust it, read again", file=sys.stderr)
        return EXIT_CUT
    return int(end.group(1))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read a board's network state over adb, read-only.")
    commands = parser.add_subparsers(dest="command", required=True)
    gate = commands.add_parser("gate", help="run on the PC that holds the board")
    gate.add_argument("--serial", help="the board, as shown by: adb devices")
    gate.add_argument("--config", help="settings file, see examples/net-state.conf")
    gate.add_argument("--adb", default="127.0.0.1:5037", help="adb server, host:port or socket path (%(default)s)")
    place = gate.add_mutually_exclusive_group()
    place.add_argument("--port", type=int, default=5038, help="local port to listen on (%(default)s)")
    place.add_argument("--socket", help="listen on this Unix socket instead")
    gate.set_defaults(run=command_gate)
    read = commands.add_parser("read", help="run where Claude Code runs")
    read.add_argument("--gate", default=os.environ.get("NET_STATE_GATE") or DEFAULT_GATE,
                      help="where the tunnel ends, socket path or host:port (%(default)s, or $NET_STATE_GATE)")
    read.add_argument("names", nargs="+", metavar="name", help=" ".join(NAMES))
    read.set_defaults(run=command_read)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
