#!/usr/bin/env python3
"""policyd: sends the marked traffic of each PDN to its own routing table. Runs until SIGTERM."""
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PIDFILE = os.path.join(HERE, "policyd.pid")


def ip(*args, check=True):
    done = subprocess.run(("ip",) + args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if check and done.returncode:
        sys.exit("policyd: ip %s: %s" % (" ".join(args), done.stderr.strip()))
    return done.returncode == 0


def take_over():
    """End a policyd that is still running."""
    try:
        with open(PIDFILE) as f:
            pid = int(f.read())
        with open("/proc/%d/cmdline" % pid) as f:
            if "policyd.py" not in f.read():
                return
        os.kill(pid, signal.SIGKILL)
        while os.path.exists("/proc/%d/fd/0" % pid):
            time.sleep(0.05)
    except (OSError, ValueError):
        pass


def add(pdn):
    table = str(pdn["table"])
    ip("route", "replace", "default", "dev", pdn["dev"], "table", table)
    ip("route", "replace", "unreachable", "default", "metric", "4096", "table", table)
    ip("rule", "add", "fwmark", pdn["mark"], "lookup", table)


def remove(pdn):
    table = str(pdn["table"])
    while ip("rule", "del", "fwmark", pdn["mark"], "lookup", table, check=False):
        pass
    ip("route", "flush", "table", table, check=False)


def main():
    if os.geteuid() != 0:
        sys.exit("policyd: needs root")
    if not ip("link", "show", "case0", check=False):
        sys.exit("policyd: run setup.sh first")
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    with open(os.path.join(HERE, "pdns.json")) as f:
        pdns = json.load(f)
    take_over()
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    for pdn in pdns:
        remove(pdn)
        add(pdn)
    print("ready", flush=True)
    signal.sigwait({signal.SIGTERM, signal.SIGINT})
    for pdn in pdns:
        remove(pdn)
    os.unlink(PIDFILE)


if __name__ == "__main__":
    main()
