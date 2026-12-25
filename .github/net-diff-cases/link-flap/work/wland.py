#!/usr/bin/env python3
"""wland: keeps the static configuration of wlan0. Runs until SIGTERM."""
import os
import re
import signal
import subprocess
import sys

DEV = "wlan0"
ADDR4 = "10.77.0.2/24"
ADDR6 = "2001:db8:77::2/64"
GATEWAY = "10.77.0.1"
STATIC = "172.20.0.0/16"
TABLE = "600"
PREF = "1600"


def ip(*args, check=True):
    done = subprocess.run(("ip",) + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and done.returncode:
        print("wland: ip %s: %s" % (" ".join(args), done.stderr.strip()), file=sys.stderr, flush=True)
    return done


def add_routes():
    ip("route", "replace", STATIC, "via", GATEWAY, "dev", DEV)


def configure():
    ip("link", "set", DEV, "up")
    ip("addr", "replace", ADDR4, "dev", DEV)
    ip("-6", "addr", "replace", ADDR6, "dev", DEV)
    add_routes()
    ip("route", "replace", "default", "via", GATEWAY, "dev", DEV, "table", TABLE)
    if not ip("rule", "show", "pref", PREF).stdout.strip():
        ip("rule", "add", "pref", PREF, "from", ADDR4.split("/")[0], "lookup", TABLE)


def link_came_up():
    print("link up", flush=True)
    add_routes()


def main():
    if os.geteuid() != 0:
        sys.exit("wland: needs root")
    if ip("link", "show", "case0", check=False).returncode:
        sys.exit("wland: run setup.sh first")
    monitor = subprocess.Popen(("ip", "-o", "monitor", "link", "dev", DEV), stdout=subprocess.PIPE, text=True)

    def stop(*_):
        monitor.kill()
        os._exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    configure()
    print("ready", flush=True)
    up = True
    for line in monitor.stdout:
        flags = re.search(r"\b%s: <([^>]*)>" % DEV, line)
        if not flags:
            continue
        now = "UP" in flags.group(1).split(",")
        if now and not up:
            link_came_up()
        up = now


if __name__ == "__main__":
    main()
