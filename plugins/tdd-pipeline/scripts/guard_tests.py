#!/usr/bin/env python3
"""PreToolUse hook of the tdd-pipeline plugin: keep each step to its own files. Python 3 standard library only.

Does nothing unless a run is active (.tdd/current names a run whose phase is not done or blocked) and the run's
mode is not subagent (configuration 3 runs without hooks). Then, for Write, Edit, MultiEdit and NotebookEdit,
and for the file writes it can see in a Bash command (redirections, sed -i, tee, rm, mv, cp, git checkout ...):

- test files are locked for the implementer agent, and for the main session in the implement, green and fix
  phases (single and reviewed mode implement in the main session);
- the designer writes only under the spec folder and its 01-design.md, and no test files;
- under .tdd/, an agent writes only its own hand-off document (01-design.md, 03-tests.md, 04-impl.md);
- while a spec change waits for the user (spec_confirm.py), nobody writes test files, and spec-agreed/ is the
  answer hook's alone.

A refused call exits 2 with the reason on stderr, which Claude Code shows to the agent. Bash cannot be fully
checked this way; snapshot_tests.py verify is the last line of defence after every round.
"""
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spec_confirm  # noqa: E402
import tddlib  # noqa: E402

FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
OWN_DOC = {"designer": "01-design.md", "test-writer": "03-tests.md", "implementer": "04-impl.md"}
LOCK_PHASES = ("implement", "green", "fix")
SEPARATORS = {";", "&&", "||", "|", "&", "|&", "(", ")", "\n"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
# One shell operator, the longest first. (( and )) stay whole: they are arithmetic, not commands.
OPERATOR = re.compile(r"&>>|<<<|&&|\|\||;;|\|&|&>|>>|>\||>&|<&|<>|<<|\(\(|\)\)|[;&|()<>]")

TEST_LOCKED = ("Test files are locked in this step: {path} was written by the test step and checked red. "
               "Change the source, not the tests. If you think a test is wrong, explain why in 04-impl.md and stop.")
SPEC_WAITS = ("The user has not confirmed the spec change yet, so {path} cannot be written. The main session goes on "
              "with spec_confirm.py show.")
ANSWER_ONLY = "Only the user's answer to the spec question changes what counts as confirmed. Ask with AskUserQuestion."

# The start of a here-document: the dash of <<- and the word that ends it.
HEREDOC = re.compile(r"<<(-?)[ \t]*((?:'[^'\n]*'|\"[^\"\n]*\"|\\.|[^\s;&|()<>'\"\\])+)")
QUOTED = re.compile(r"'[^']*'?")
ANSI_QUOTED = re.compile(r"'(?:\\.|[^'\\])*'?", re.S)  # $'it\'s'
SHELL_READS = re.compile(r"(?:^|[\s;&|(/])(?:ba|da|k|z)?sh(?:\s+-\S*)*\s*$")


def check(rel, role, phase, run, spec_dir, via_bash):
    """Return (counter name, refusal message), or None to allow."""
    if rel is None:
        return None
    if rel == tddlib.TDD_DIR or rel.startswith(tddlib.TDD_DIR + "/"):
        if role in OWN_DOC:
            own = "%s/%s/%s" % (tddlib.TDD_DIR, os.path.basename(run), OWN_DOC[role])
            if rel != own:
                return ("blocked_other_edits",
                        "Under .tdd/ you write only your own hand-off document, %s. The other files there belong "
                        "to other steps and the scripts." % own)
        return None
    is_test = tddlib.is_test_file(rel, run)
    if role == "implementer" or (role == "main" and phase in LOCK_PHASES):
        return ("blocked_test_edits", TEST_LOCKED.format(path=rel)) if is_test else None
    if role == "designer":
        if is_test:
            return ("blocked_other_edits",
                    "The designer does not write tests; the test step does. Put test hints in 01-design.md.")
        if not via_bash and not (rel + "/").startswith(spec_dir.rstrip("/") + "/"):
            return ("blocked_other_edits",
                    "During design, write only spec files under %s/ and 01-design.md. The fix itself is the "
                    "implementer's step." % spec_dir.rstrip("/"))
    return None


def check_confirm(rel, root, run):
    """The same, for a run that asks the user to confirm a spec change."""
    if rel is None or not spec_confirm.enabled(run):
        return None
    agreed = tddlib.rel_to_root(os.path.join(run, spec_confirm.AGREED), root)
    if rel == agreed or rel.startswith(agreed + "/"):
        return ("blocked_other_edits", ANSWER_ONLY)
    if tddlib.is_test_file(rel, run) and spec_confirm.waiting(root, run):
        return ("blocked_other_edits", SPEC_WAITS.format(path=rel))
    return None


def one_line(command):
    """COMMAND with ` ; ` for each line break that ends a command, and without comments and here-document texts.

    A line break inside quotes is text, and one behind a backslash joins two lines. `"$(...)"` holds commands with
    quotes of their own. The text of a here-document stays when a shell reads it, and when its end is missing, since
    `1<<2` is none."""
    out, inside, texts = [], [], []  # inside: the open `"` and `(`; texts: here-documents that begin on the next line
    i = line = 0  # line: where the current one begins in out
    while i < len(command):
        c = command[i]
        quoted = inside[-1:] == ['"']
        if c == "\\":
            if command[i + 1:i + 2] != "\n":
                out.append(command[i:i + 2])
            i += 2
            continue
        if c == '"' and quoted or c == ")" and inside[-1:] == ["("]:
            inside.pop()
        elif c == '"' or c == "(" and (not quoted or command[i - 1:i] == "$"):
            inside.append(c)
        elif quoted:
            pass
        elif c == "'":
            m = (ANSI_QUOTED if command[i - 1:i] == "$" else QUOTED).match(command, i)
            out.append(m.group())
            i = m.end()
            continue
        elif c == "#" and (i == 0 or command[i - 1] in " \t\n;&|()"):
            end = command.find("\n", i)
            i = len(command) if end < 0 else end
            continue
        elif command.startswith("<<<", i):
            out.append("<<<")
            i += 3
            continue
        elif command.startswith("<<", i):
            m = HEREDOC.match(command, i)
            if m and not SHELL_READS.search("".join(out[line:])):
                texts.append((m.group(1), re.sub(r"[\"'\\]", "", m.group(2))))
            out.append(m.group() if m else "<<")
            i += len(out[-1])
            continue
        elif c == "\n":
            i += 1
            for dash, end in texts:
                m = re.compile(r"^%s%s\r?$" % (r"\t*" if dash else "", re.escape(end)), re.M).search(command, i)
                i = min(m.end() + 1, len(command)) if m else i
            texts = []
            out.append(" ; ")
            line = len(out)
            continue
        out.append(c)
        i += 1
    return "".join(out)


def split_commands(command):
    command = one_line(command)
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        tokens = list(lex)
    except ValueError:
        tokens = command.split()
    # shlex gives operators written without a space between them as one token, such as `;>` or `)&&`.
    tokens = [t for tok in tokens for t in (OPERATOR.findall(tok) if tok and not tok.strip(";&|()<>") else [tok])]
    cmds, cur = [], []
    for tok in tokens:
        if tok in SEPARATORS:
            if cur:
                cmds.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        cmds.append(cur)
    return cmds


def perl_in_place(args):
    """Whether perl gets its -i switch, alone or in a group like -pi. In -Mstrict and -Ilib the i is part of a value."""
    args = list(args)
    while args:
        arg = args.pop(0)
        if not arg.startswith("-") or arg in ("-", "--"):
            return False  # the script; what follows is for it
        for n, c in enumerate(arg[1:], 2):
            if c == "i":
                return True
            if c in "eEI" and n == len(arg) and args:
                args.pop(0)  # the value is the next word
            if c in "eEIMmCdDFVx":
                break  # the rest of the word is a value
    return False


def bash_targets(command, root):
    """Paths a shell command visibly writes, as absolute paths."""
    base = root
    targets = []

    def add(path, cwd):
        if path and not path.startswith("&") and path != "-" and not path.startswith("/dev/"):
            targets.append(os.path.normpath(os.path.join(cwd, path)))

    for words in split_commands(command):
        args = []
        i = 0
        while i < len(words):
            w = words[i]
            if w in REDIRECTS or (w.isdigit() and i + 1 < len(words) and words[i + 1] in REDIRECTS):
                if w.isdigit():
                    i += 1
                if i + 1 < len(words):
                    add(words[i + 1], base)
                i += 2
                continue
            if w in ("<", "<<", "<<<", ">&", "<&"):
                i += 2
                continue
            args.append(w)
            i += 1
        while args and "=" in args[0] and not args[0].startswith(("-", "/", ".")):
            args = args[1:]  # VAR=value prefixes
        if not args:
            continue
        name = os.path.basename(args[0])
        rest = args[1:]
        plain = [a for a in rest if not a.startswith("-")]
        if name == "cd":
            base = os.path.normpath(os.path.join(base, plain[0])) if plain else root
        elif name == "sed" and any(a.startswith("-i") or a.startswith("--in-place") or
                                   (a.startswith("-") and not a.startswith("--") and "i" in a[1:]) for a in rest):
            for a in plain:
                add(a, base)
        elif name == "perl" and perl_in_place(rest):
            for a in plain:
                add(a, base)
        elif name in ("tee", "rm", "truncate", "unlink", "shred", "touch"):
            for a in plain:
                add(a, base)
        elif name == "mv":
            for a in plain:
                add(a, base)
        elif name in ("cp", "install", "ln", "rsync") and len(plain) >= 2:
            dest = plain[-1]
            if dest.endswith("/") or os.path.isdir(os.path.join(base, dest)):
                for src in plain[:-1]:
                    add(os.path.join(dest, os.path.basename(src.rstrip("/"))), base)
            else:
                add(dest, base)
        elif name == "dd":
            for a in rest:
                if a.startswith("of="):
                    add(a[3:], base)
        elif name == "git" and plain and plain[0] in ("checkout", "restore", "rm", "mv"):
            for a in plain[1:]:
                add(a, base)
    return targets


def refuse(run, counter, msg):
    tddlib.bump(run, counter)
    sys.stderr.write(msg + "\n")
    return 2


def main():
    data = tddlib.read_hook_input(sys.stdin)
    if not data:
        return 0
    root = tddlib.project_dir(data)
    run = tddlib.active_run(root)
    if run is None:
        return 0
    mode = tddlib.run_mode(run)
    if mode == "subagent":
        return 0
    role = tddlib.role_of(data.get("agent_type"))
    if role != "main" and role not in ("designer", "design-reviewer", "test-writer", "implementer",
                                       "code-reviewer", "final-reviewer", "review-merger", "test-checker"):
        return 0  # another plugin's or a built-in agent
    phase = tddlib.read_phase(run)
    spec_dir = str(tddlib.read_doc(os.path.join(run, "00-task.md")).get("spec_dir") or "specs")
    tool = data.get("tool_name")
    tin = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    if tool in FILE_TOOLS:
        paths = [tin.get("file_path") or tin.get("notebook_path")]
        via_bash = False
    elif tool == "Bash":
        paths = bash_targets(str(tin.get("command") or ""), root)
        via_bash = True
    else:
        return 0
    if via_bash and "spec_answer.py" in str(tin.get("command")) and spec_confirm.enabled(run):
        return refuse(run, "blocked_other_edits", ANSWER_ONLY)
    for path in paths:
        rel = tddlib.rel_to_root(path, root)
        refused = check_confirm(rel, root, run) or check(rel, role, phase, run, spec_dir, via_bash)
        if refused:
            return refuse(run, *refused)
    return 0


if __name__ == "__main__":
    sys.exit(main())
