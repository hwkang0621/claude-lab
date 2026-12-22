#!/usr/bin/env python3
"""Turn raw SELinux AVC log lines into deduplicated denial records.

Reads audit.log, `ausearch` (raw or -i), dmesg, journalctl or logcat text from
files or stdin. Python 3 standard library only, so it runs on a build host or
on a target that has python3; it needs no audit tools.

    avc_parse.py [--source T] [--target T] [--class C] [--comm NAME] [--details] [--json] [FILE ...]
                                          (no FILE or "-" reads stdin)

A log with many different denials is printed as a summary, one line per source type, target type and
class, kept short enough to read in one go. The filters narrow it down, down to every denial in full
with all its file names and paths; --details prints everything in full whatever the size.

Exit status: 0 denials or grants found, 1 no AVC records, 2 usage or I/O error.
"""
import argparse
import json
import re
import sys

KERNEL_TYPES = {"1400": "AVC", "1107": "USER_AVC", "1300": "SYSCALL", "1302": "PATH", "1307": "CWD"}

HEADER_RE = re.compile(r"\btype=(\w+)\s+(?:msg=)?audit\((?P<ts>[^)]*?):(?P<serial>\d+)\)")
AVC_RE = re.compile(r"avc:\s+(?P<kind>denied|granted)\s+\{\s*(?P<perms>[^}]*?)\s*\}\s+for\s+(?P<rest>.*)")
KV_RE = re.compile(r"""(?P<key>[A-Za-z_][\w-]*)=(?:"(?P<q>[^"]*)"|'(?P<sq>[^']*)'|(?P<v>\S+))""")
RAW_TS_RE = re.compile(r"^\d+\.\d+$")
HEX_RE = re.compile(r"^(?:[0-9A-F]{2})+$")
HEXABLE = {"name", "path", "comm", "exe", "cwd", "proctitle"}

GENERIC_TARGETS = {"default_t", "file_t", "unlabeled_t", "unlabeled", "default", "no_access_t"}
GENERIC_SOURCES = {"initrc_t", "unconfined_service_t", "init_t", "kernel"}
INIT_COMMS = {"systemd", "init", "(systemd)"}
DANGEROUS = {
    "execmem", "execstack", "execheap", "execmod", "mmap_zero", "sys_module", "sys_admin",
    "mac_admin", "mac_override", "setenforce", "load_policy", "sys_rawio", "relabelto",
    "relabelfrom", "setcurrent", "dyntransition", "ptrace", "module_load",
}
PORT_PERMS = {"name_bind", "name_connect"}
# Text output: more unique denials than this and the summary is printed instead of every record.
SUMMARY_OVER = 40
SUMMARY_CHARS = 24000   # a terminal tool shows about 30,000 characters of one command's output
SHOWN = 5               # names or paths per denial in the text output, unless filtered
RULES_HEADING = "# naive allow rules (what audit2allow would emit; not a fix to apply as-is)"
KEEP_EXTRA = ("dest", "src", "laddr", "lport", "faddr", "fport", "saddr", "daddr",
              "capability", "ioctlcmd", "key", "msgtype")
HINT_TEXT = {
    "permissive": "permissive=1: access was allowed and only logged; it will fail once enforcing",
    "generic-target-label": "target has a default/generic label: most likely a file-labeling problem, not a missing rule",
    "generic-source-domain": "source runs in a generic init domain: the process probably never transitioned to its own domain",
    "dangerous-perm": "permission is rarely safe to allow: fix the code or the design first",
    "port-label-or-boolean": "network port check: look for a port label or a boolean before writing a rule",
    "dbus": "D-Bus mediation by the bus daemon: rules need the class dbus (and usually both directions)",
    "mls-level-differs": "MLS/MCS levels differ: a type rule alone may not fix it",
    "ioctl-xperm": "ioctl with a command number: policy may restrict it with allowxperm",
}


def _value(m, interpreted):
    if m.group("q") is not None:
        return m.group("q")
    if m.group("sq") is not None:
        return m.group("sq")
    v = m.group("v")
    key = m.group("key")
    if not interpreted and key in HEXABLE and HEX_RE.match(v):
        try:
            return bytes.fromhex(v).decode("utf-8", "replace")
        except ValueError:
            return v
    return v


def parse_kv(text, interpreted):
    out = {}
    for m in KV_RE.finditer(text):
        out.setdefault(m.group("key"), _value(m, interpreted))
    return out


def split_context(ctx):
    parts = ctx.split(":", 3)
    if len(parts) < 3:
        return None, None
    return parts[2], (parts[3] if len(parts) == 4 else "")


def parse_line(line):
    """Return (record_type, ts, serial, payload) or None for lines we ignore."""
    h = HEADER_RE.search(line)
    rtype = ts = serial = None
    if h:
        rtype = KERNEL_TYPES.get(h.group(1), h.group(1))
        ts, serial = h.group("ts").strip(), h.group("serial")
    avc = AVC_RE.search(line)
    if avc:
        if rtype not in ("AVC", "USER_AVC"):
            rtype = "USER_AVC" if "msg='avc:" in line else "AVC"
        return rtype, ts, serial, avc
    if rtype in ("SYSCALL", "PATH", "CWD"):
        return rtype, ts, serial, line[h.end():]
    return None


def hints_for(rec):
    hints = []
    stype, ttype, slevel, tlevel = rec["stype"], rec["ttype"], rec["slevel"], rec["tlevel"]
    perms = set(rec["perms"])
    if rec["permissive"]:
        hints.append("permissive")
    if ttype in GENERIC_TARGETS:
        hints.append("generic-target-label")
    if stype in GENERIC_SOURCES and not (stype == "init_t" and set(rec["comms"]) <= INIT_COMMS):
        hints.append("generic-source-domain")
    if perms & DANGEROUS:
        hints.append("dangerous-perm")
    if perms & PORT_PERMS:
        hints.append("port-label-or-boolean")
    if rec["tclass"] == "dbus":
        hints.append("dbus")
    if slevel and tlevel and slevel != tlevel and ("c" in slevel or "c" in tlevel):
        hints.append("mls-level-differs")
    if "ioctl" in perms and rec["extra"].get("ioctlcmd"):
        hints.append("ioctl-xperm")
    return hints


def _add(lst, value, limit=None):
    if value and value not in lst and (limit is None or len(lst) < limit):
        lst.append(value)


def matches(rec, source=None, target=None, tclass=None, comm=None):
    """Whether a denial record passes the command line filters (exact type and class, exact comm)."""
    return ((not source or rec["stype"] == source) and (not target or rec["ttype"] == target)
            and (not tclass or rec["tclass"] == tclass) and (not comm or comm in rec["comms"]))


def apply_filters(result, **filters):
    """The analyze() result reduced to the matching denials, with counts and rules to fit."""
    if not any(filters.values()):
        return result
    denials = [d for d in result["denials"] if matches(d, **filters)]
    granted = [d for d in result["granted"] if matches(d, **filters)]
    return dict(result, denials=denials, granted=granted, events=sum(d["count"] for d in denials),
                naive_rules=naive_rules(denials),
                hint_text={h: HINT_TEXT[h] for d in denials + granted for h in d["hints"]})


def analyze(stream):
    syscalls, paths, cwds = {}, {}, {}
    raw = []  # (kind, rtype, ts, serial, fields)
    unparsed = 0
    for line in stream:
        parsed = parse_line(line.rstrip("\n"))
        if not parsed:
            continue
        rtype, ts, serial, payload = parsed
        interpreted = bool(ts) and not RAW_TS_RE.match(ts)
        if rtype == "SYSCALL":
            syscalls[serial] = parse_kv(payload, interpreted)
            continue
        if rtype == "PATH":
            kv = parse_kv(payload, interpreted)
            if kv.get("name") and kv.get("nametype", "NORMAL") in ("NORMAL", "CREATE", "DELETE"):
                paths.setdefault(serial, []).append(kv["name"])
            continue
        if rtype == "CWD":
            cwds[serial] = parse_kv(payload, interpreted).get("cwd")
            continue
        rest = payload.group("rest")
        if rtype == "USER_AVC":
            rest = rest.split("'", 1)[0] if "'" in rest else rest
        fields = parse_kv(rest, interpreted)
        if not all(k in fields for k in ("scontext", "tcontext", "tclass")):
            unparsed += 1
            continue
        perms = sorted(set(payload.group("perms").split()))
        raw.append((payload.group("kind"), rtype, ts, serial, perms, fields))

    groups, granted, order = {}, [], []
    for kind, rtype, ts, serial, perms, f in raw:
        stype, slevel = split_context(f["scontext"])
        ttype, tlevel = split_context(f["tcontext"])
        permissive = {"1": True, "0": False}.get(f.get("permissive"))
        key = (kind, f["scontext"], f["tcontext"], f["tclass"], tuple(perms), permissive)
        rec = groups.get(key)
        if rec is None:
            rec = {
                "source": rtype, "perms": perms, "tclass": f["tclass"],
                "scontext": f["scontext"], "tcontext": f["tcontext"],
                "stype": stype, "ttype": ttype, "slevel": slevel, "tlevel": tlevel,
                "permissive": permissive, "count": 0, "first_seen": ts, "last_seen": ts,
                "comms": [], "exe": [], "names": [], "paths": [], "pids": [],
                "dbus": [], "extra": {}, "serials": [],
            }
            groups[key] = rec
            order.append(key)
        rec["count"] += 1
        rec["last_seen"] = ts or rec["last_seen"]
        _add(rec["serials"], serial, 10)
        sc = syscalls.get(serial, {})
        _add(rec["comms"], f.get("comm") or sc.get("comm"))
        _add(rec["exe"], f.get("exe") if rtype == "AVC" else None)
        _add(rec["exe"], sc.get("exe"))
        _add(rec["names"], f.get("name"))
        _add(rec["paths"], f.get("path"))
        for p in paths.get(serial, []):
            if not p.startswith("/") and cwds.get(serial):
                p = cwds[serial].rstrip("/") + "/" + p
            _add(rec["paths"], p)
        _add(rec["pids"], f.get("pid") or f.get("spid"))
        if f["tclass"] == "dbus":
            member = ".".join(x for x in (f.get("interface"), f.get("member")) if x)
            _add(rec["dbus"], " ".join(x for x in (f.get("msgtype"), member, f.get("dest") and "dest=" + f["dest"]) if x))
        for k in KEEP_EXTRA:
            if k in f and not (f["tclass"] == "dbus" and k in ("dest", "msgtype")):
                _add(rec["extra"].setdefault(k, []), f[k])

    denials = []
    for key in order:
        rec = groups[key]
        rec["hints"] = hints_for(rec)
        if not rec["extra"]:
            del rec["extra"]
        if key[0] == "granted":
            granted.append(rec)
            continue
        denials.append(rec)

    return {
        "events": sum(d["count"] for d in denials),
        "denials": denials,
        "granted": granted,
        "naive_rules": naive_rules(denials),
        "unparsed_avc_lines": unparsed,
        "hint_text": {h: HINT_TEXT[h] for d in denials + granted for h in d["hints"]},
    }


def naive_rules(denials):
    """One allow rule per (source, target, class), as audit2allow would write it."""
    rules = {}
    for rec in denials:
        rules.setdefault((rec["stype"], rec["ttype"], rec["tclass"]), set()).update(rec["perms"])
    out = []
    for (s, t, c), perms in rules.items():
        p = sorted(perms)
        perm_txt = p[0] if len(p) == 1 else "{ " + " ".join(p) + " }"
        out.append("allow %s %s:%s %s;" % (s, "self" if s == t else t, c, perm_txt))
    return out


def summary_rows(denials):
    """{source type: [row, ...]}: denials that differ only in permission, user, role or level become one row."""
    rows = {}
    for d in denials:
        key = (d["stype"], d["ttype"], d["tclass"], d["permissive"])
        row = rows.setdefault(key, {"count": 0, "perms": set(), "comms": [], "files": [], "hints": []})
        row["count"] += d["count"]
        row["perms"].update(d["perms"])
        for c in d["comms"]:
            _add(row["comms"], c)
        for f in d["paths"] or d["names"] or d["dbus"]:
            _add(row["files"], f)
        for h in d["hints"]:
            if h != "permissive":
                _add(row["hints"], h)
    by_source = {}
    for (s, t, c, permissive), row in rows.items():
        files = row["files"]
        text = "  x%d -> %s : %s { %s }%s" % (row["count"], t, c, " ".join(sorted(row["perms"])),
                                              "  permissive=1" if permissive else "")
        if row["comms"]:
            text += "  comm=" + _shown(row["comms"], 3)
        if files:
            text += "  file=" + files[0] + (" (+%d more)" % (len(files) - 1) if len(files) > 1 else "")
        if row["hints"]:
            text += "  [" + ", ".join(row["hints"]) + "]"
        by_source.setdefault(s, []).append((row["count"], text))
    return by_source


def render_summary(r, limit=SUMMARY_CHARS, rules=False):
    """Every source domain, then its rows. Domains with the most rows are left out first when it gets long,
    so a domain with a few rare denials is never hidden behind a noisy one."""
    by_source = summary_rows(r["denials"])
    order = sorted(by_source, key=lambda s: -sum(n for n, _ in by_source[s]))
    head = ["# %d unique denial(s) from %d event(s), summarized per source type, target type and class; "
            "%d granted; %d unparsed AVC line(s)"
            % (len(r["denials"]), r["events"], len(r["granted"]), r["unparsed_avc_lines"]),
            "# Narrow it down for full records with every path, and the matching rules: --source TYPE, "
            "--target TYPE, --class CLASS, --comm NAME (or --details for everything)"]
    blocks = {}
    for s in order:
        rows = sorted(by_source[s], key=lambda x: -x[0])
        blocks[s] = ["%s: %d event(s), %d row(s)" % (s, sum(n for n, _ in rows), len(rows))] + [t for _, t in rows]
    size = sum(len(x) + 1 for b in blocks.values() for x in b)
    for s in sorted(order, key=lambda s: -len(blocks[s])):
        if size <= limit:
            break
        size -= sum(len(x) + 1 for x in blocks[s][1:])
        blocks[s] = [blocks[s][0] + "  (rows not shown: --source %s)" % s]
    out = head + [x for s in order for x in blocks[s]]
    used = {h for d in r["denials"] for h in d["hints"]}
    if used:
        out.append("# hints")
        out.extend("  %s: %s" % (h, t) for h, t in HINT_TEXT.items() if h in used)
    if rules and r["naive_rules"]:
        out.append(RULES_HEADING)
        out.extend("  " + x for x in r["naive_rules"])
    return "\n".join(out)


def _shown(values, limit):
    if limit is None or len(values) <= limit:
        return ",".join(values)
    return ",".join(values[:limit]) + " (+%d more)" % (len(values) - limit)


def render_text(r, limit=SHOWN):
    out = []
    out.append("# %d unique denial(s) from %d event(s); %d granted; %d unparsed AVC line(s)"
               % (len(r["denials"]), r["events"], len(r["granted"]), r["unparsed_avc_lines"]))
    for i, d in enumerate(r["denials"] + r["granted"], 1):
        kind = "granted" if d in r["granted"] else "denied"
        perm = "permissive=%s" % {True: "1", False: "0", None: "?"}[d["permissive"]]
        out.append("[%d] %s { %s } %s -> %s : %s  x%d  %s  (%s)" % (
            i, kind, " ".join(d["perms"]), d["stype"], d["ttype"], d["tclass"], d["count"], perm, d["source"]))
        out.append("    scontext=%s tcontext=%s" % (d["scontext"], d["tcontext"]))
        info = []
        for label, key in (("comm", "comms"), ("exe", "exe"), ("name", "names"), ("path", "paths"), ("dbus", "dbus")):
            if d[key]:
                info.append("%s=%s" % (label, _shown(d[key], limit)))
        for k, v in d.get("extra", {}).items():
            info.append("%s=%s" % (k, _shown(v, limit)))
        if info:
            out.append("    " + "  ".join(info))
        if d["first_seen"]:
            out.append("    seen %s .. %s" % (d["first_seen"], d["last_seen"]))
        if d["hints"]:
            out.append("    hints: " + ", ".join(d["hints"]))
    if r["hint_text"]:
        out.append("# hints")
        for h, t in r["hint_text"].items():
            out.append("  %s: %s" % (h, t))
    if r["naive_rules"]:
        out.append(RULES_HEADING)
        out.extend("  " + x for x in r["naive_rules"])
    return "\n".join(out)


def _utf8_stdio():
    """Read and print UTF-8 everywhere. On Windows, Python defaults to the console's legacy code page
    (cp949, cp1252), which can't print emoji or many non-ASCII titles and paths."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv=None):
    _utf8_stdio()
    ap = argparse.ArgumentParser(description="Deduplicate SELinux AVC denials from log text.")
    ap.add_argument("files", nargs="*", help="log files; none or '-' reads stdin")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    ap.add_argument("--source", metavar="TYPE", help="only denials with this source type (domain)")
    ap.add_argument("--target", metavar="TYPE", help="only denials with this target type")
    ap.add_argument("--class", dest="tclass", metavar="CLASS", help="only denials of this object class")
    ap.add_argument("--comm", metavar="NAME", help="only denials caused by this process name")
    ap.add_argument("--details", action="store_true", help="every denial in full, however many there are")
    args = ap.parse_args(argv)

    lines = []
    try:
        for name in args.files or ["-"]:
            if name == "-":
                lines.extend(sys.stdin.read().splitlines(True))
            else:
                with open(name, encoding="utf-8", errors="replace") as fh:
                    lines.extend(fh.readlines())
    except OSError as e:
        print("avc_parse: %s" % e, file=sys.stderr)
        return 2

    filters = {"source": args.source, "target": args.target, "tclass": args.tclass, "comm": args.comm}
    filtered = any(filters.values())
    everything = analyze(lines)
    result = apply_filters(everything, **filters)
    if filtered and everything["denials"] and not result["denials"] and not result["granted"]:
        print("no denial matches; source types in this log: %s"
              % ", ".join(sorted({d["stype"] for d in everything["denials"]})))
        return 1
    if not result["denials"] and not result["granted"]:
        if args.json:
            print(json.dumps(result, indent=1))
        else:
            print("no AVC records found (%d unparsed AVC line(s)); look for lines containing 'avc:'"
                  % result["unparsed_avc_lines"])
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
    elif len(result["denials"]) > SUMMARY_OVER and not args.details:
        print(render_summary(result, rules=filtered))
    elif filtered or args.details:
        print(render_text(result, limit=None))
    else:
        print(render_text(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
