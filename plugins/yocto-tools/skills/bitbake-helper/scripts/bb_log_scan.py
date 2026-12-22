#!/usr/bin/env python3
"""Pull the failing tasks, their logs and the likely cause out of BitBake output.

Reads BitBake console output, a task log (temp/log.do_<task>.<pid>), or pasted
local.conf / .bb / .bbappend lines, from files or stdin. Python 3 standard
library only; it does not need a BitBake environment.

    bb_log_scan.py [--json] [--no-follow] [FILE ...]   (no FILE or "-" reads stdin)

When the console output names a "Logfile of failure" that exists on this
machine, the task log is scanned too (use --no-follow to skip that).

Exit status: 0 something recognised, 1 nothing BitBake-like found, 2 usage or I/O error.
"""
import argparse
import json
import os
import re
import sys

MAX_EVIDENCE = 3
MAX_FIRST_ERRORS = 5     # tool errors that belong to no failed task
MAX_TASK_ERRORS = 3      # first tool errors kept per failed task, and as many of the last ones
MAX_LINE = 240

# BitBake's own failure lines.
TASK_ERR_RE = re.compile(r"^(?:ERROR|WARNING): (?P<pf>[^\s:]+) do_(?P<task>\w+): (?P<msg>.*)$")
TASK_FAILED_RE = re.compile(
    r"^ERROR: Task \((?P<path>[^)]*?\.bb(?:append)?):do_(?P<task>\w+)\) failed with exit code '(?P<code>[^']*)'"
)
SUMMARY_ITEM_RE = re.compile(r"^\s+(?P<path>(?:(?:mc:[^:]+:)?virtual:[^:]+:)?/\S+\.bb):do_(?P<task>\w+)\s*$")
LOGFILE_RE = re.compile(r"Logfile of failure stored in: (?P<log>\S+)")
PF_RE = re.compile(r"^(?P<pn>.+)-(?P<pv>[^-]+)-(?P<pr>r\d+(?:\.\d+)*)$")
# BitBake prints a failed task's log under its ERROR lines, each line prefixed with "| ".
LOG_LINE_RE = re.compile(r"^\| ?")
SECTION_END_RE = re.compile(r"^(?:NOTE: recipe \S+: task do_\w+: Failed|ERROR: Task \()")
# What BitBake prints while nothing is wrong. Recipe names and "_setscene" in it are not symptoms.
PROGRESS_RE = re.compile(
    r"^(?:\| ?)?(?:NOTE: (?:Running (?:setscene |noexec )?task |recipe \S+: task \S+ (?:Started|Succeeded)|"
    r"Reconnecting to bitbake server|Starting bitbake server|Direct dependencies are |Installed into sysroot|"
    r"Skipping as already exists)|DEBUG: )")
# cargo and ninja echo whole command lines, with words like "error" in feature and file names.
COMMAND_ECHO_RE = re.compile(r"^(?:\| ?)?\s*(?:[\d:.]+ +)?(?:Running `|\[\d+/\d+\] )")
# make passing a failure up through its levels: where it failed, not why.
MAKE_CASCADE_RE = re.compile(r"make(?:\[\d+\])?: \*\*\* ")
# A compiler quoting source code under its message: "  100 |   write!(f, "parsing error: {}")".
QUOTED_SOURCE_RE = re.compile(r"^(?:\| ?)?\s*(?:[\d:.]+ +)?\d+ *[|+-] ")
RECIPE_FILE_RE = re.compile(r"(?:^|/)(?P<pn>[^/_]+)(?:_(?P<pv>[^/]+?))?\.bb$")

# Lines that mark input as BitBake-related even when nothing failed.
BITBAKE_MARKERS = re.compile(
    r"^(?:NOTE|ERROR|WARNING|DEBUG): |Build Configuration:|Loading cache|Parsing recipes|"
    r"Initialising tasks|Sstate summary|\bbitbake\b|\bdo_[a-z_]+\b"
)

# Tool errors inside a task log (compiler, linker, make, scripts).
TOOL_ERROR_RE = re.compile(
    r"(?:^|[\s:])(?:fatal )?error:|undefined reference to|cannot find -l|ld returned \d+ exit status|"
    r"No such file or directory|\*\*\* \[.*\] Error \d+|Killed signal terminated|\(signal: \d+|out of memory|"
    r"command not found|Permission denied|CMake Error|configure: error:|meson\.build:\d+:\d+: ERROR"
)
NOT_AN_ERROR_RE = re.compile(r"-Werror|-Wno-error|error\.[ch]\b|\berror_\w+|strerror")

# Hint id -> (pattern, what it usually means). Order is roughly most specific first.
HINTS = [
    ("pseudo-abort",
     r"abort\(\)ing pseudo|pseudo: path mismatch|pseudo: inode mismatch|Pseudo_Abort|pseudo: .*mismatch",
     "pseudo's file database no longer matches the files: something changed files in ${D}/${WORKDIR} "
     "outside a fakeroot task, or the workdir is stale"),
    ("pseudo-other",
     r"\bpseudo\b(?!/|_).*(?:error|failed|abort|unknown|not supported|couldn't|could not)",
     "pseudo (BitBake's fakeroot) failed; check the host distro is supported by this release"),
    ("old-override-syntax",
     r"contains an operation using the old override syntax",
     "metadata uses the pre-honister override syntax (_append, _pn-foo); it must use ':'"),
    ("dangling-bbappend",
     r"No recipes available for:|No recipes in default available for:",
     "a .bbappend matches no recipe (version in its file name differs from the recipe, or the recipe's layer is missing)"),
    ("missing-provider",
     r"Nothing (?:R)?PROVIDES '",
     "no layer provides this dependency, or the recipe that would was skipped (see 'was skipped' lines)"),
    ("recipe-skipped",
     r"was skipped: ",
     "a recipe exists but was skipped (COMPATIBLE_MACHINE, LICENSE_FLAGS, a missing DISTRO_FEATURE ...)"),
    ("multiple-providers",
     r"Multiple \.bb files are due to be built which each provide|Multiple providers are available for",
     "two recipes provide the same thing; choose one with PREFERRED_PROVIDER / PREFERRED_RPROVIDER"),
    ("parse-error",
     r"\bParseError\b|Failure expanding variable|ExpansionError|Unable to parse|SyntaxError",
     "the metadata itself failed to parse or expand: fix the file and line named in the message"),
    ("fetch",
     r"Fetcher failure|Unable to fetch URL|FetchError|Unable to resolve '|Failed to fetch URL|"
     r"Unable to find revision|Checksum mismatch|Missing SRC_URI checksum|no checksum specified",
     "fetching sources failed: URL, SRCREV/branch, checksum, network or proxy"),
    ("license-checksum",
     r"LIC_FILES_CHKSUM|\[license-checksum\]|The new md5 checksum is",
     "the license file changed or LIC_FILES_CHKSUM points to the wrong file or lines"),
    ("qa",
     r"QA Issue:",
     "a packaging QA check failed; the [tag] at the end of the line names it"),
    ("hash-mismatch",
     r"basehash value changed|Taskhash mismatch|metadata is not deterministic",
     "a task's signature changes between parses: something non-deterministic (date, path, random) is in its variables"),
    ("setscene",
     r"^(?:ERROR|WARNING): .*_setscene\b|setscene task .* failed|Unable to unpack sstate",
     "restoring from sstate failed; usually harmless (BitBake rebuilds), but repeated failures point at a bad sstate mirror"),
    ("missing-header",
     r"fatal error: [^:]+: No such file or directory",
     "a header is missing at compile time: usually a missing DEPENDS, or an include path that ignores the sysroot"),
    ("missing-library",
     r"cannot find -l\w+|undefined reference to",
     "linking failed: a missing DEPENDS, a library order problem, or LDFLAGS not passed through"),
    ("host-contamination",
     r"-I/usr/include\b|-L/usr/lib\b|host-user-contaminated|CROSS COMPILE Badness|"
     r"is unsafe for cross-compilation",
     "the build looked at the build host's /usr instead of the target sysroot"),
    ("oom",
     r"Killed signal terminated program|signal: 9, SIGKILL|virtual memory exhausted|out of memory|Cannot allocate memory",
     "the host ran out of memory: lower BB_NUMBER_THREADS / PARALLEL_MAKE or add swap"),
    ("disk-full",
     r"No space left on device|disk space monitor action is \"STOPTASKS\"|disk space monitor action is \"HALT\"",
     "the build disk is full: rm_work, clean tmp/ or move TMPDIR / SSTATE_DIR / DL_DIR"),
    ("lock",
     r"(?:Unable|Failed|Timeout|could not).*bitbake server|bitbake server.*(?:fail|did not|not respond|time)|"
     r"bitbake\.(?:lock|sock)|(?:hold|waiting for|obtain|acquire).*\block\b|is locked by another",
     "another BitBake is running in this build directory, or a stale lock/server is left over"),
]
HINTS = [(h, re.compile(p, re.I if h in ("oom", "disk-full", "pseudo-other") else 0), t) for h, p, t in HINTS]

HINT_TEXT = {h: t for h, _, t in HINTS}
HINT_TEXT.update({
    "old-override-in-config":
        "an assignment uses the pre-honister override syntax; since Yocto 3.4 it is silently a different "
        "variable (EXTERNALSRC_pn-foo) or a parse error (FOO_append); use ':' (EXTERNALSRC:pn-foo, FOO:append)",
    "externalsrc":
        "EXTERNALSRC is set: check it is applied with `bitbake-getvar -r <recipe> EXTERNALSRC`",
    "externalsrc-not-inherited":
        "EXTERNALSRC appears but no `inherit externalsrc` / `INHERIT += \"externalsrc\"` line was seen; "
        "without it the variable does nothing",
    "externalsrc-not-applied":
        "EXTERNALSRC appears but do_fetch/do_unpack still ran: the setting did not reach the recipe",
    "externalsrc-relative":
        "EXTERNALSRC must be an absolute path",
})

OLD_OVERRIDE_RE = re.compile(
    r"^\s*(?:export\s+)?(?P<var>[A-Za-z0-9_${}.\-]+?)_(?P<op>append|prepend|remove)(?:_[\w${}\-]+)?\s*(?:\?\?|\?|\+|\.|:)?="
    r"|^\s*(?:export\s+)?(?P<var2>[A-Z][A-Z0-9_]*)_(?P<ov>pn|class|task|virtclass)-[\w${}.+\-]+\s*(?:\?\?|\?|\+|\.|:)?="
)
EXTERNALSRC_RE = re.compile(r"^\s*EXTERNALSRC(?P<ov>[:_][^\s?+.:=]*)?\s*(?:\?\?|\?|\+|\.|:)?=\s*\"(?P<val>[^\"]*)\"")
INHERIT_EXTERNALSRC_RE = re.compile(r"^\s*(?:inherit\b.*\bexternalsrc\b|INHERIT\s*(?:\+|:append)?\s*=.*\bexternalsrc\b)")
FETCH_TASK_RE = re.compile(r"\bdo_(?:fetch|unpack|patch)\b")


def clip(line):
    line = line.rstrip("\n")
    return line if len(line) <= MAX_LINE else line[: MAX_LINE - 3] + "..."


def clip_around(line, match):
    """clip(), but a long line keeps the part that matched: a compiler command can be 10,000 characters long
    with "(signal: 9, SIGKILL: kill)" at its end."""
    if match.end() <= MAX_LINE - 3 or len(line) <= MAX_LINE:
        return clip(line)
    start = max(match.start() - 110, 80)     # what failed usually stands just before the matched words
    return "%s ... %s" % (line[:80], line[start:start + MAX_LINE - 85])


def split_pf(pf):
    m = PF_RE.match(pf)
    if m:
        return m.group("pn"), m.group("pv"), m.group("pr")
    return pf, None, None


def recipe_from_path(path):
    """PN from a recipe path; "virtual:native:/x/foo_1.0.bb" is the recipe foo-native."""
    m = RECIPE_FILE_RE.search(path)
    if not m:
        return None
    pn = m.group("pn")
    if "virtual:native:" in path and not pn.endswith("-native"):
        return pn + "-native"
    if "virtual:nativesdk:" in path and not pn.startswith("nativesdk-"):
        return "nativesdk-" + pn
    return pn


def shape(line):
    """The error without what differs between repeats of it: line numbers, times, paths."""
    return re.sub(r"\d+", "0", re.sub(r"\S*/", "", LOG_LINE_RE.sub("", line)))


class Scan:
    def __init__(self):
        self.tasks = {}          # (pn, task) -> dict
        self.hints = {}          # hint -> {"count": n, "evidence": [...]}
        self.first_errors = []
        self.recognised = False
        self.externalsrc_lines = []
        self.inherit_externalsrc = False
        self.fetch_tasks_seen = False
        self.logs_followed = []

    def task(self, pn, task):
        key = (pn, task)
        if key not in self.tasks:
            self.tasks[key] = {"recipe": pn, "task": "do_" + task, "pf": None, "recipe_file": None,
                               "log": None, "log_readable": None, "messages": [],
                               "errors": [], "last_errors": [], "error_count": 0}
        return self.tasks[key]

    def hint(self, h, where, line):
        entry = self.hints.setdefault(h, {"count": 0, "evidence": []})
        entry["count"] += 1
        if len(entry["evidence"]) < MAX_EVIDENCE:
            entry["evidence"].append({"at": where, "line": clip(line)})

    def tool_error(self, task, where, line, match):
        """Keep the first different errors of a task and the last ones: the cause is among the first unless
        those were harmless probes (configure tests), and then it is next to the end."""
        entry = {"at": where, "line": LOG_LINE_RE.sub("", clip_around(line, match)).strip()}
        if task is None:
            if len(self.first_errors) < MAX_FIRST_ERRORS:
                self.first_errors.append(entry)
            return
        task["error_count"] += 1
        kind = shape(line)
        known = task.setdefault("_kinds", set())
        if kind in known:
            return
        known.add(kind)
        if MAKE_CASCADE_RE.search(line) and task["errors"]:
            return
        if len(task["errors"]) < MAX_TASK_ERRORS:
            task["errors"].append(entry)
        else:
            task["last_errors"] = (task["last_errors"] + [entry])[-MAX_TASK_ERRORS:]

    def feed(self, name, lines, owner=None):
        """owner: the task whose own log this is, so its errors are filed under that task."""
        last_task = None
        section = owner      # the failed task whose log lines are being printed
        for no, raw in enumerate(lines, 1):
            line = raw.rstrip("\n")
            where = "%s:%d" % (name, no)
            if not self.recognised and BITBAKE_MARKERS.search(line):
                self.recognised = True
            if FETCH_TASK_RE.search(line) and re.search(r"Running task|NOTE: |Started|Succeeded", line):
                self.fetch_tasks_seen = True
            if PROGRESS_RE.match(line):
                continue

            m = TASK_ERR_RE.match(line)
            if m and line.startswith("ERROR"):
                pn, pv, pr = split_pf(m.group("pf"))
                t = self.task(pn, m.group("task"))
                t["pf"] = m.group("pf")
                msg = m.group("msg").strip()
                if msg and len(t["messages"]) < MAX_EVIDENCE and clip(msg) not in t["messages"]:
                    t["messages"].append(clip(msg))
                last_task = t
                section = owner or t
                self.recognised = True
            m = TASK_FAILED_RE.match(line)
            if m:
                pn = recipe_from_path(m.group("path")) or m.group("path")
                t = self.task(pn, m.group("task"))
                t["recipe_file"] = m.group("path")
                last_task = t
                self.recognised = True
            m = SUMMARY_ITEM_RE.match(line)
            if m:
                pn = recipe_from_path(m.group("path"))
                if pn:
                    t = self.task(pn, m.group("task"))
                    t["recipe_file"] = t["recipe_file"] or m.group("path")
            m = LOGFILE_RE.search(line)
            if m:
                log = m.group("log")
                target = last_task
                if target is None:
                    lm = re.search(r"/([^/]+)/[^/]+/temp/log\.do_(\w+)", log)
                    if lm:
                        target = self.task(lm.group(1), lm.group(2))
                if target is not None:
                    target["log"] = log
                self.recognised = True

            matched = set()
            for h, rx, _ in HINTS:
                if h == "pseudo-other" and "pseudo-abort" in matched:
                    continue
                if rx.search(line):
                    matched.add(h)
                    self.hint(h, where, line)

            m = TOOL_ERROR_RE.search(line)
            if (m and not line.startswith(("ERROR: ", "WARNING: ", "NOTE: "))
                    and not NOT_AN_ERROR_RE.search(line) and not QUOTED_SOURCE_RE.match(line)
                    and not COMMAND_ECHO_RE.match(line)):
                self.tool_error(section, where, line, m)
            if owner is None and SECTION_END_RE.match(line):
                section = None

            # Pasted configuration / recipe lines.
            if not line.lstrip().startswith("#"):
                if OLD_OVERRIDE_RE.search(line):
                    self.hint("old-override-in-config", where, line)
                    self.recognised = True
                em = EXTERNALSRC_RE.match(line)
                if em:
                    self.externalsrc_lines.append({"at": where, "line": clip(line.strip())})
                    self.recognised = True
                    val = em.group("val")
                    if val and not val.startswith(("/", "${", "$")):
                        self.hint("externalsrc-relative", where, line)
                if INHERIT_EXTERNALSRC_RE.search(line):
                    self.inherit_externalsrc = True

    def finish(self):
        if self.externalsrc_lines:
            for e in self.externalsrc_lines[:MAX_EVIDENCE]:
                self.hint("externalsrc", e["at"], e["line"])
            if not self.inherit_externalsrc:
                e = self.externalsrc_lines[0]
                self.hint("externalsrc-not-inherited", e["at"], e["line"])
            if self.fetch_tasks_seen:
                e = self.externalsrc_lines[0]
                self.hint("externalsrc-not-applied", e["at"], e["line"])


def read_lines(path):
    if path == "-":
        return "<stdin>", sys.stdin.read().splitlines(True)
    with open(path, encoding="utf-8", errors="replace") as fh:
        return path, fh.readlines()


def scan(inputs, follow=True):
    s = Scan()
    for name, lines in inputs:
        s.feed(name, lines)
    if follow:
        seen = {name for name, _ in inputs}
        for t in list(s.tasks.values()):
            log = t["log"]
            if not log:
                continue
            base = os.path.basename(log)
            if not base.startswith("log.do_"):
                t["log_readable"] = False
                continue
            if log in seen:
                t["log_readable"] = True
                continue
            try:
                name, lines = read_lines(log)
            except OSError:
                t["log_readable"] = False
                continue
            t["log_readable"] = True
            seen.add(log)
            s.logs_followed.append(log)
            s.feed(name, lines, owner=t)
    s.finish()
    return s


def result(s):
    hints = []
    for h, entry in s.hints.items():
        hints.append({"hint": h, "meaning": HINT_TEXT.get(h, ""), "count": entry["count"],
                      "evidence": entry["evidence"]})
    order = [h for h, _, _ in HINTS] + [h for h in HINT_TEXT if h not in {x for x, _, _ in HINTS}]
    hints.sort(key=lambda e: order.index(e["hint"]) if e["hint"] in order else len(order))
    return {
        "failed_tasks": [{k: v for k, v in t.items() if not k.startswith("_")} for t in s.tasks.values()],
        "first_errors": s.first_errors,
        "hints": hints,
        "externalsrc": s.externalsrc_lines,
        "logs_followed": s.logs_followed,
    }


def render(res):
    out = []
    tasks = res["failed_tasks"]
    out.append("Failed tasks (%d):" % len(tasks) if tasks else "Failed tasks: none named")
    for t in tasks:
        label = t["pf"] or t["recipe"]
        out.append("  %s %s  [%s]" % (t["recipe"], t["task"], label))
        if t["recipe_file"]:
            out.append("    recipe: %s" % t["recipe_file"])
        if t["log"]:
            state = {True: "scanned", False: "not readable here", None: "not followed"}[t["log_readable"]]
            out.append("    log: %s (%s)" % (t["log"], state))
        for msg in t["messages"]:
            out.append("    says: %s" % msg)
        for title, key in (("first tool errors (usually the cause)", "errors"), ("last tool errors", "last_errors")):
            if t[key]:
                out.append("    %s:" % title)
                out.extend("      %s: %s" % (e["at"], e["line"]) for e in t[key])
        if t["error_count"] > len(t["errors"]) + len(t["last_errors"]):
            out.append("    (%d error lines in all; repeats and the middle are left out)" % t["error_count"])
    if res["first_errors"]:
        out.append("First tool errors (the first one is usually the cause):")
        for e in res["first_errors"]:
            out.append("  %s: %s" % (e["at"], e["line"]))
    if res["hints"]:
        out.append("Hints:")
        for h in res["hints"]:
            out.append("  %s (x%d): %s" % (h["hint"], h["count"], h["meaning"]))
            for e in h["evidence"]:
                out.append("    %s: %s" % (e["at"], e["line"]))
    else:
        out.append("Hints: none matched; read the first ERROR line and the task log")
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
    ap = argparse.ArgumentParser(description="Find the failing BitBake tasks and the likely cause.")
    ap.add_argument("files", nargs="*", help="console output, task logs or conf lines; none or '-' reads stdin")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    ap.add_argument("--no-follow", action="store_true", help="do not open the task logs the output points to")
    args = ap.parse_args(argv)
    inputs = []
    try:
        for f in args.files or ["-"]:
            inputs.append(read_lines(f))
    except OSError as e:
        print("bb_log_scan: %s" % e, file=sys.stderr)
        return 2
    s = scan(inputs, follow=not args.no_follow)
    res = result(s)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(render(res))
    if not (s.recognised or res["hints"] or res["failed_tasks"] or res["first_errors"]):
        print("bb_log_scan: no BitBake output, task log or recipe/config lines recognised", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
