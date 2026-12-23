#!/usr/bin/env python3
"""Read a board's network state over adb without giving anyone a shell on it (SPEC-005).

  net_state.py gate --serial <adb serial> [--port 5038]   on the PC that holds the board
  net_state.py read <name>...                             where Claude Code runs

The gate takes one line of names, checks it against a fixed list and only then runs net-state.sh on the board.
It listens on this PC only; an SSH tunnel opened from the PC carries that port to the other machine. The adb port
itself is never handed over. Python 3.8 or newer, standard library only, Linux and Windows.
"""
import argparse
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


def answer(data, board, send):
    """Handle one request; returns the exit code sent, or EXIT_CUT when no end mark was sent."""
    names = parse_request(data)
    if names is None:
        send(b"[gate] name not allowed; names: " + " ".join(NAMES).encode("ascii") + b"\n## end rc=%d\n" % EXIT_NAME)
        return EXIT_NAME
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
        if tail:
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


def serve(server, board):
    """One request at a time, for ever."""
    while True:
        conn, _ = server.accept()
        with conn:
            data = b""
            try:
                conn.settimeout(REQUEST_TIMEOUT)
                data = receive_request(conn)
                conn.settimeout(board.timeout)
                code = answer(data, board, conn.sendall)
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
        if settings["mask"] == "on":
            raise ConfigError("mask=on is not available yet")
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
    log(f"board {serial}, listening on {args.socket or '127.0.0.1:%d' % args.port}; stop with Ctrl+C")
    try:
        serve(server, Board(serial, script, args.adb))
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
