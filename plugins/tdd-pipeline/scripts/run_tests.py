#!/usr/bin/env python3
"""Build and run the tests of a tdd-pipeline run. Python 3 standard library only.

    run_tests.py red      after the tests are written, before any fix: the new tests must fail.
                          Writes red: yes|no|build-error|timeout into 03-tests.md. Exit 0 only for yes.
                          After the final review it writes red_after_review and leaves red alone.
    run_tests.py green    after an implementation round: put back changed tests, then build and run the new
                          tests and the whole suite. Writes 05-test-result.md. Exit 0 only for pass.
    run_tests.py summary  one line from 05-test-result.md

Commands come from the front matter: build_command and test_command from 01-design.md (else 00-task.md),
new_test_command from 03-tests.md (else test_command). A compile error is not a red test, except a missing
function or C++ method that 01-design.md lists under new_functions (stop or Timer::stop; only the last name is
compared). Full output goes to .tdd/<run>/logs/; the result document keeps the failing test names and at most
40 lines around the first failure.
"""
import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snapshot_tests  # noqa: E402
import tddlib  # noqa: E402

DEFAULT_TIMEOUT = 300
EXCERPT_LINES = 40
BODY_LINES = 60

FAIL_PATTERNS = (
    re.compile(r"^\s*\S+:\d+:(\w+):FAIL\b"),                       # Unity
    re.compile(r"^\s*FAIL(?:ED)?:?\s+(\S+)"),                      # automake, custom runners
    re.compile(r"^\s*not ok \d+\s*-?\s*(.+?)\s*$"),                 # TAP
    re.compile(r"^\s*\[\s+FAILED\s+\]\s+([A-Za-z_][\w./:]*)"),     # googletest
    re.compile(r"^\s*\d+/\d+ Test\s+#\d+: (\S+) \.+\*+\s*Failed"),  # CTest
    re.compile(r"^\s*(\S+:\d+):.*Assertion .* failed"),            # assert()
)
COMPILER_ERROR = re.compile(r"(:\d+(:\d+)?: (fatal )?error:|^\S+: error:|\berror: ld returned|undefined reference to)")
# The part before the name: a return type, namespaces and classes. Read without template arguments, which can hold
# any type: `char* net::Box<void (int)>::put<char*>(int)' is `char* net::Box::put(int)' here.
UNDEFINED = re.compile(r"undefined reference to [`'\u2018\"](?:[\w~*&, ]+::)*(\w+)")
MISSING_FUNC = (
    re.compile(r"implicit declaration of function [`'\u2018\"](\w+)"),
    re.compile(r"call to undeclared function [`'\u2018\"](\w+)"),
    re.compile(r"[`'\u2018\"](\w+)[`'\u2019\"] (?:was not declared|undeclared)"),
    re.compile(r"has no member named [`'\u2018\"](\w+)"),
    re.compile(r"[`'\u2018\"](\w+)[`'\u2019\"] is not a member of"),
)
QUOTED = re.compile(r"[`'\u2018\"]([^`'\u2018\u2019\"]*)['\u2019\"]")
ERROR_AT = re.compile(r"^(.+?):(\d+):(\d+): error: (.*)")
SOURCE_AT = re.compile(r"^\s*(\d+) \| (.*)")  # g++ 9 and later print the source line below an error
MACRO_AT = re.compile(r"^(.+?):(\d+):(\d+): note: in expansion of macro ")
SYNTAX_ERROR = re.compile(r"expected |qualified-id in declaration before ")
MACRO_FOLLOW_UP = "expected primary-expression before '(' token"
NOT_CODE = re.compile(
    r"(?P<number>(?<!\w)\d(?:'?\w)*)"  # 1'000 is no character literal
    r"|(?P<comment>/\*.*?\*/|//.*)"
    r"|R\"(?P<end>[^()\\ ]*)\(.*?\)(?P=end)\"|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'")
# An operator without its operand, in front of a closing bracket or behind an opening one. int*, int& and int&& are types.
DANGLING = re.compile(r"(?:[+/%|^=!~?:]|-(?!>)|(?<!\w)\d[\w']*\s*[*&]+)\s*(?=[,>)\]]|$)|(?:^|[(,\[])\s*[/%|^=?]")
MESSAGE_START = re.compile(r"\berror: |(?=\bundefined reference to )")
OTHER_PROBLEM = re.compile(
    r"(^\s*g?make(?:\[\d+\])?: \*\*\*|\[tdd-pipeline\] timed out\b"
    r"|\b(?:Segmentation fault|Aborted|Assertion .* failed|Bus error)\b"
    r"|\b(?:ERROR|WARNING): \w+Sanitizer: |: runtime error: "  # first line of a sanitizer report
    # first line of a valgrind error; its banner and summary are also printed when nothing is wrong
    r"|==\d+== (?:Invalid (?:read|write|free)\b|Mismatched free\b|Conditional jump or move depends"
    r"|Use of uninitialised value|Syscall param |Source and destination overlap|Jump to the invalid address"
    r"|Argument '\w+' of function|.* (?:definitely|possibly) lost in loss record|Possible data race))"
)
FIRST_PROBLEM = re.compile(r"(\berror:|\bFAIL\b|(?<![-/\w])fail(?:ed|ures?)\b(?!\.\w)|\bnot ok\b|\bAssertion\b|\bAbort(?:ed)?\b|\bSegmentation\b|\btimed out\b)", re.I)
NO_FAILURES = re.compile(r"\b0 (?:\w+ )?fail(?:ed|ures?)\b|\bfail(?:ed|ures?)\s*[:=]\s*0\b", re.I)


def command_error(run):
    """An error message when a command in the hand-off documents is a description, not a command."""
    for name, key in (("01-design.md", "build_command"), ("00-task.md", "build_command"),
                      ("01-design.md", "test_command"), ("00-task.md", "test_command"),
                      ("03-tests.md", "new_test_command")):
        value = tddlib.read_doc(os.path.join(run, name)).get(key)
        why = tddlib.command_problem(value) if isinstance(value, str) else None
        if why:
            return ("%s %s is not a shell command: %s. Write the command that runs as written, "
                    "or leave it empty." % (name, key, why))
    return None


def commands(run):
    task = tddlib.read_doc(os.path.join(run, "00-task.md"))
    design = tddlib.read_doc(os.path.join(run, "01-design.md"))
    tests = tddlib.read_doc(os.path.join(run, "03-tests.md"))

    def pick(*vals):
        for v in vals:
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""

    build = pick(design.get("build_command"), task.get("build_command"))
    suite = pick(design.get("test_command"), task.get("test_command"))
    new = pick(tests.get("new_test_command"), suite)
    funcs = design.get("new_functions")
    return build, new, suite, [str(f) for f in funcs] if isinstance(funcs, list) else []


class Runner:
    def __init__(self, root, run, timeout, label):
        self.root, self.run, self.label = root, run, label
        self.deadline = time.monotonic() + timeout
        self.timeout = timeout
        self.steps = []

    def step(self, name, cmd):
        remaining = self.deadline - time.monotonic()
        log = os.path.join(self.run, "logs", "%s-%s.log" % (self.label, name))
        if remaining <= 0:
            out, rc, timed_out = "", 124, True
        else:
            proc = subprocess.Popen(cmd, shell=True, cwd=self.root, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
            timed_out = False
            try:
                data, _ = proc.communicate(timeout=remaining)
            except subprocess.TimeoutExpired:
                timed_out = True
                killpg = getattr(os, "killpg", None)  # not on Windows
                try:
                    if killpg is None:
                        raise OSError("no process groups")
                    killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    proc.kill()
                data, _ = proc.communicate()
            out = data.decode("utf-8", "replace")
            rc = 124 if timed_out else proc.returncode
        if timed_out:
            out += "\n[tdd-pipeline] timed out after %d s (build and tests share one limit)\n" % self.timeout
        with open(log, "w", encoding="utf-8") as f:
            f.write("$ %s\n%s" % (cmd, out))
        res = {"name": name, "cmd": cmd, "rc": rc, "out": out, "timed_out": timed_out,
               "log": tddlib.rel_to_root(log, self.root)}
        self.steps.append(res)
        return res


def failed_names(out):
    names = []
    for line in out.splitlines():
        for pat in FAIL_PATTERNS:
            m = pat.match(line)
            if m:
                name = m.group(1).strip()
                if name and not name.isdigit() and name not in names:
                    names.append(name)
                break
    return names


def without_template_args(text):
    """TEXT without <...>, nested ones included, and without the [abi:...] tag that g++ puts after some names."""
    while True:
        stripped = re.sub(r"<[^<>]*>|\[abi:\w+\]", "", text)
        if stripped == text:
            return text
        text = stripped


def bare_name(function):
    """'int net::Box<int>::put<int>(int)' -> 'put': compilers name a missing method without class or template args."""
    words = re.findall(r"\w+", without_template_args(function).split("(")[0])
    return words[-1] if words else function


def names_any(line, functions):
    """Whether the message of an error LINE is about one of FUNCTIONS: it quotes the name and is no syntax error.

    The path in front does not count: tests/test_stop.cc is no reason to accept a syntax error in that file. Neither
    is `expected ';' before 'stop'`, which quotes the word where the syntax broke, whatever it names."""
    message = MESSAGE_START.split(line, maxsplit=1)[-1]
    if SYNTAX_ERROR.match(message):
        return False
    return any(set(re.findall(r"\w+", quoted)) & functions for quoted in QUOTED.findall(message))


def screen_width(char):
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def byte_width(char):
    return len(char.encode("utf-8", "replace"))


def text_index(source, column, width):
    """The index in SOURCE of a 1-based g++ COLUMN, or None. WIDTH measures one character."""
    left = column - 1
    for i, char in enumerate(source):
        if left <= 0:
            return i if left == 0 else None
        left -= width(char)
    return len(source) if left == 0 else None


def code_only(source):
    """SOURCE with every literal as zeros and every comment as spaces: same length, no brackets that close nothing."""
    def blank(m):
        return m.group() if m.group("number") else (" " if m.group("comment") else "0") * len(m.group())
    return NOT_CODE.sub(blank, source)


def list_end(source, start):
    """The index of the bracket that closes the <...> or (...) at START, or None: not closed, or an empty argument.

    < and > are brackets only in a <...>, and there not inside parentheses: <(a > b)> ends at the second >."""
    stack, arg = [source[start]], start + 1
    for i in range(start + 1, len(source)):
        c = source[i]
        if c in "([{" or (c == "<" and stack[-1] == "<"):
            stack.append(c)
        elif c in ")]}" or (c == ">" and stack[-1] == "<"):
            if stack.pop() + c not in ("()", "[]", "{}", "<>"):
                return None
        if not stack or (c == "," and len(stack) == 1):
            only = not stack and arg == start + 1  # <> and () have no arguments
            if not only and not source[arg:i].strip():
                return None
            arg = i + 1
        if not stack:
            return i
    return None


def template_call(source, start):
    """(index of '<', index of '>', index of '(') of the call `name<...>(` whose name is at START, or None.

    Also None when the template arguments have a syntax error of their own, as in `stop<1 +>(1)`."""
    m = re.compile(r"\w+\s*<").match(source, start)
    close = list_end(source, m.end() - 1) if m else None
    if close is None or ";" in source[m.end():close] or DANGLING.search(source[m.end():close]):
        return None
    paren = re.compile(r"\s*\(").match(source, close + 1)
    return (m.end() - 1, close, paren.end() - 1) if paren else None


def missing_calls(lines, functions):
    """{(path, line): [(source, code, start, (<, >, paren), width)]} for each error in LINES about a template call to
    one of FUNCTIONS. START is the index of the name in the source line that g++ prints below the error; CODE is that
    line without literals and comments."""
    calls = {}
    for line, below in zip(lines, lines[1:]):
        at, shown = ERROR_AT.match(line), SOURCE_AT.match(below)
        if not at or not shown or shown.group(1) != at.group(2) or not names_any(line, functions):
            continue
        source = shown.group(2)
        code = code_only(source)
        # Columns are screen columns since g++ 11 and bytes before. The wrong width does not end up on the name.
        for width in (byte_width,) if source.isascii() else (screen_width, byte_width):
            start = text_index(source, int(at.group(3)), width)
            name = re.compile(r"\w+").match(code, start) if start is not None else None
            call = template_call(code, start) if name and name.group() in functions else None
            if call:
                calls.setdefault(at.group(1, 2), []).append((source, code, start, call, width))
    return calls


def follow_up_errors(lines, functions):
    """Indexes of the errors in LINES that g++ adds after a missing method called with template arguments.

    Without the method, `t.stop<int>(1)` reads as `t.stop < int > (1)`, so g++ also reports the syntax of that
    expression. The messages differ with the arguments, so the place decides: inside the <...> of the call or at the
    `)` of its empty `()`. The one place outside the call is a macro that has the call in its arguments and puts it
    in a declaration, like EXPECT_TRUE of googletest. Any other error, also on the same line, is not a follow-up."""
    calls = missing_calls(lines, functions)
    found = set()
    owner = None  # index of the error that a note belongs to, when its message is the one for such a macro
    for i, line in enumerate(lines):
        at = ERROR_AT.match(line)
        if at:
            owner = i if at.group(4) == MACRO_FOLLOW_UP else None
        place = at or MACRO_AT.match(line)
        if not place:
            continue
        for source, code, start, (opening, closing, paren), width in calls.get(place.group(1, 2), ()):
            index = text_index(source, int(place.group(3)), width)
            if index is None:
                continue
            if at and SYNTAX_ERROR.match(at.group(4)) and (
                    opening < index <= closing
                    or index > paren and code[index:index + 1] == ")" and not code[paren + 1:index].strip()):
                found.add(i)
            macro = re.compile(r"\w+\s*\(").match(code, index)
            if owner is not None and macro and macro.end() <= start < (list_end(code, macro.end() - 1) or 0):
                found.add(owner)
    return found


def classify_red(out, new_functions):
    """'yes' for a failing test or a missing new function, 'build-error' for any other compile/link error."""
    missing = set()
    for pat in MISSING_FUNC:
        missing.update(pat.findall(out))
    lines = out.splitlines()
    for line in lines:
        if "undefined reference to" in line:
            missing.update(UNDEFINED.findall(without_template_args(line)))
    errors = [i for i, l in enumerate(lines) if COMPILER_ERROR.search(l)]
    if not errors and not missing:
        return "yes"
    if missing and missing <= {bare_name(f) for f in new_functions}:
        unexplained = {i for i in errors if not names_any(lines[i], missing) and "ld returned" not in lines[i]}
        return "yes" if unexplained <= follow_up_errors(lines, missing) else "build-error"
    return "build-error"


def is_strong_problem(line):
    return (any(pat.match(line) for pat in FAIL_PATTERNS)
            or bool(COMPILER_ERROR.search(line))
            or bool(OTHER_PROBLEM.search(line)))


def excerpt(out):
    lines = out.splitlines()
    # Prefer real failure, compiler or make lines over loose "error" words (e.g. -Werror, error.c).
    idx = next((i for i, l in enumerate(lines) if is_strong_problem(l)), None)
    if idx is None:
        idx = next((i for i, l in enumerate(lines) if FIRST_PROBLEM.search(NO_FAILURES.sub("", l))), None)
    if idx is None:
        return lines[max(0, len(lines) - EXCERPT_LINES):]
    start = max(0, idx - 10)
    return lines[start:start + EXCERPT_LINES]


def ensure_tests_doc(run):
    path = os.path.join(run, "03-tests.md")
    if not os.path.exists(path):
        tddlib.write_doc(path, {"test_files": []})
    return path


def red(root, run, timeout):
    bad = command_error(run)
    if bad:
        return 2, {"error": bad}
    build, new, _suite, funcs = commands(run)
    if not new:
        return 2, {"error": "no test command: set new_test_command in 03-tests.md or test_command in 01-design.md"}
    r = Runner(root, run, timeout, "red")
    result = None
    if build and build != new:
        b = r.step("build", build)
        if b["timed_out"]:
            result = "timeout"
        elif b["rc"] != 0:
            result = classify_red(b["out"], funcs)
    if result is None:
        t = r.step("new-tests", new)
        if t["timed_out"]:
            result = "timeout"
        elif t["rc"] == 0:
            result = "no"
        else:
            result = classify_red(t["out"], funcs)
    reviewed = os.path.exists(os.path.join(run, "06-code-review.md"))
    tddlib.set_front_matter_key(ensure_tests_doc(run), "red_after_review" if reviewed else "red", result)
    tddlib.bump(run, "red_checks")
    logs = [s["log"] for s in r.steps]
    return (0 if result == "yes" else 1), {"red": result, "logs": logs}


def green(root, run, timeout):
    bad = command_error(run)
    if bad:
        return 2, {"error": bad}
    build, new, suite, _funcs = commands(run)
    if not new:
        return 2, {"error": "no test command: set new_test_command in 03-tests.md or test_command in 01-design.md"}
    restored = {"changed": [], "deleted": [], "added": []}
    if tddlib.guard_enabled(tddlib.run_mode(run)):
        restored = snapshot_tests.verify(root, run)
    touched = restored["changed"] + restored["deleted"] + restored["added"]
    round_no = tddlib.bump(run, "green_rounds")
    r = Runner(root, run, timeout, "green%d" % round_no)
    steps_ok = True
    if build and build != new:
        steps_ok = r.step("build", build)["rc"] == 0
    new_res = r.step("new-tests", new) if steps_ok else None
    suite_res = None
    if steps_ok and suite and suite != new:
        suite_res = r.step("suite", suite)
    failed = failed_names(new_res["out"]) if new_res and new_res["rc"] != 0 else []
    regressions = []
    if suite_res and suite_res["rc"] != 0:
        regressions = [n for n in failed_names(suite_res["out"]) if n not in failed] or \
            ["test_command exit %d" % suite_res["rc"]]
    passed = all(s["rc"] == 0 for s in r.steps) and not touched
    status = "pass" if passed else "fail"

    body = []
    if touched:
        body.append("Test files were changed during implementation and have been put back: %s. "
                    "This round counts as failed." % ", ".join(touched))
    for s in r.steps:
        if s["rc"] == 0:
            continue
        head = "### %s: %s (exit %d), full log %s" % (s["name"], s["cmd"], s["rc"], s["log"])
        body.extend(["", head, "```"] + excerpt(s["out"]) + ["```"])
        break
    if len(body) > BODY_LINES:
        body = body[:BODY_LINES - 1] + ["```"]
    front = {"status": status, "round": round_no, "failed": failed, "regressions": regressions,
             "restored_tests": touched, "logs": [s["log"] for s in r.steps]}
    tddlib.write_doc(os.path.join(run, "05-test-result.md"), front, "\n".join(body).strip("\n"))
    return (0 if passed else 1), {"status": status, "round": round_no, "failed": failed,
                                  "regressions": regressions, "restored_tests": touched}


def summary(run):
    res = tddlib.read_doc(os.path.join(run, "05-test-result.md"))
    if not res:
        return 1, "status=none"
    line = "status=%s round=%s failed=%s regressions=%s" % (
        res.get("status"), res.get("round"), ",".join(res.get("failed") or []) or "-",
        ",".join(res.get("regressions") or []) or "-")
    return (0 if res.get("status") == "pass" else 1), line


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=("red", "green", "summary"))
    p.add_argument("--root", help="project folder (default: $CLAUDE_PROJECT_DIR or the current folder)")
    p.add_argument("--timeout", type=int, default=int(os.environ.get("TDD_TEST_TIMEOUT", DEFAULT_TIMEOUT)),
                   help="seconds for build and tests together (default 300)")
    args = p.parse_args(argv)
    root = tddlib.project_dir(root=args.root)
    run = tddlib.current_run(root) if args.cmd == "summary" else tddlib.active_run(root)
    if run is None:
        print(json.dumps({"error": "no active tdd-pipeline run"}))
        return 2
    if args.cmd == "summary":
        rc, line = summary(run)
        print(line)
        return rc
    rc, out = (red if args.cmd == "red" else green)(root, run, args.timeout)
    print(json.dumps(out, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
