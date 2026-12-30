"""Shared helpers for the tdd-pipeline scripts. Python 3 standard library only.

Run state lives in the work folder:

    .tdd/current            id of the active run
    .tdd/mode               optional default mode for new runs (single, reviewed, subagent, locked, lean)
    .tdd/second-reviewer    optional opencode model that also reviews in reviewed mode (see second_review.py)
    .tdd/confirm-spec       optional: `on` stops a run that changed the spec until the user confirms (spec_confirm.py)
    .tdd/test-patterns      optional: which files are tests, one pattern per line, instead of DEFAULT_TEST_PATTERNS
    .tdd/<run-id>/phase     current step; hooks do nothing when it is done or blocked
    .tdd/<run-id>/NN-*.md   hand-off documents with a YAML front matter (see skills/tdd-pipeline/handoff.md)

The front matter parser reads the small YAML subset the hand-off documents use: scalars, quoted strings,
inline lists, block lists of scalars or of flat mappings, and one level of nested mapping.
"""
import fnmatch
import json
import os
import re
import shlex
import shutil

TDD_DIR = ".tdd"
MODES = ("single", "reviewed", "subagent", "locked", "lean")
DEFAULT_MODE = "single"  # ADR 0012: one context with the test lock did as well as role-split agents for half the cost
PLUGIN = "tdd-pipeline"
DEFAULT_TEST_PATTERNS = ("tests/**", "test_*.c", "*_test.c", "*_test.cc")
SKIP_DIRS = {".git", TDD_DIR, "node_modules", "__pycache__"}
INACTIVE_PHASES = ("done", "blocked")
GREEN_ROUND_LIMIT = 3


# Words a shell runs itself, so they are never "not found" on PATH.
SHELL_WORDS = {"cd", ".", "source", "export", "env", "set", "unset", "test", "[", "true", "false", ":", "exit",
               "if", "for", "while", "until", "case", "!", "exec", "eval", "command", "time", "echo", "printf"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def command_problem(cmd):
    """Why CMD cannot be a shell command, or None. Catches a description written where a command belongs.

    Only the first word is checked: it must be a shell word, a path (it may not exist yet), or a program on
    PATH. Leading VAR=value assignments are skipped. An empty command is not a problem here."""
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    try:
        words = shlex.split(cmd, comments=True)
    except ValueError as e:
        return "cannot be read as a shell command (%s)" % e
    words = [w for w in words if not ASSIGNMENT.match(w)]
    if not words:
        return None
    first = words[0]
    if first in SHELL_WORDS or "/" in first or first[0] in "({$" or shutil.which(first):
        return None
    return "%r is not a program on PATH" % first


# ---------------------------------------------------------------- front matter

def _scalar(text):
    s = text.strip()
    if s == "":
        return ""
    if s[0] in "\"'" and s[-1] == s[0] and len(s) >= 2:
        if s[0] == '"':
            try:
                return json.loads(s)
            except ValueError:
                return s[1:-1]
        return s[1:-1].replace("''", "'")
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_scalar(p) for p in _split_inline(inner)]
    if s in ("null", "~"):
        return None
    if s in ("true", "false"):
        return s == "true"
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    return s


def _split_inline(inner):
    parts, buf, quote = [], "", None
    for ch in inner:
        if quote:
            buf += ch
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf += ch
        elif ch == ",":
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    return [p for p in (x.strip() for x in parts) if p != ""]


def _strip_comment(line):
    # A '#' starts a comment only outside quotes and after whitespace.
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def split_front_matter(text):
    """Return (front matter text or None, body)."""
    if not text.startswith("---"):
        return None, text
    lines = text.splitlines(keepends=True)
    if lines[0].strip() != "---":
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "".join(lines[1:i]), "".join(lines[i + 1:])
    return None, text


def parse_yaml_subset(fm):
    data = {}
    lines = [(_strip_comment(l)) for l in fm.splitlines()]
    lines = [l for l in lines if l.strip()]
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith((" ", "\t")):
            i += 1
            continue
        m = re.match(r"([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if not m:
            i += 1
            continue
        key, rest = m.group(1), m.group(2)
        if rest.strip() != "":
            data[key] = _scalar(rest)
            i += 1
            continue
        # Block value: indented lines that follow.
        block = []
        i += 1
        while i < len(lines) and lines[i].startswith((" ", "\t", "-")):
            block.append(lines[i])
            i += 1
        data[key] = _parse_block(block)
    return data


def _parse_block(block):
    if not block:
        return None
    first = block[0].lstrip()
    if first.startswith("- ") or first == "-":
        items = []
        current = None
        item_indent = None
        for raw in block:
            stripped = raw.lstrip()
            indent = len(raw) - len(stripped)
            if stripped.startswith("-") and (item_indent is None or indent <= item_indent):
                item_indent = indent
                body = stripped[1:].strip()
                m = re.match(r"([A-Za-z_][\w-]*)\s*:\s*(.*)$", body)
                if m and not body.startswith(("\"", "'")):
                    current = {m.group(1): _scalar(m.group(2))}
                    items.append(current)
                else:
                    current = None
                    items.append(_scalar(body))
            else:
                m = re.match(r"([A-Za-z_][\w-]*)\s*:\s*(.*)$", stripped)
                if m and isinstance(current, dict):
                    current[m.group(1)] = _scalar(m.group(2))
        return items
    mapping = {}
    for raw in block:
        m = re.match(r"\s*([^:]+?)\s*:\s*(.*)$", raw)
        if m:
            mapping[m.group(1).strip().strip("\"'")] = _scalar(m.group(2))
    return mapping


def parse_front_matter(text):
    fm, body = split_front_matter(text)
    if fm is None:
        return {}, body
    return parse_yaml_subset(fm), body


def read_doc(path):
    try:
        with open(path, encoding="utf-8") as f:
            return parse_front_matter(f.read())[0]
    except OSError:
        return {}


def yaml_value(value):
    """Render a value for a single front matter line."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(yaml_value(v) for v in value) + "]"
    s = str(value)
    if s == "" or re.search(r"[:#\[\]{},&*!|>'\"%@`]|^\s|\s$|^-", s) or s in ("true", "false", "null", "~") \
            or re.fullmatch(r"-?\d+", s):
        return json.dumps(s, ensure_ascii=False)
    return s


def set_front_matter_key(path, key, value):
    """Set one top-level key in a document's front matter by editing lines, keeping the rest as written."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        text = ""
    line = "%s: %s\n" % (key, yaml_value(value))
    fm, body = split_front_matter(text)
    if fm is None:
        new = "---\n" + line + "---\n" + text
    else:
        out, replaced, skipping = [], False, False
        for l in fm.splitlines(keepends=True):
            if skipping:
                if l.startswith((" ", "\t", "-")) and l.strip():
                    continue
                skipping = False
            if re.match(r"%s\s*:" % re.escape(key), l):
                out.append(line)
                replaced = True
                skipping = True
                continue
            out.append(l)
        if not replaced:
            if out and not out[-1].endswith("\n"):
                out[-1] += "\n"
            out.append(line)
        new = "---\n" + "".join(out) + "---\n" + body
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)


def write_doc(path, front, body=""):
    lines = ["---"]
    for k, v in front.items():
        lines.append("%s: %s" % (k, yaml_value(v)))
    lines.append("---")
    text = "\n".join(lines) + "\n"
    if body:
        text += body if body.endswith("\n") else body + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def write_review(path, key, message):
    """Save the review a reviewer ended with: its last front matter block that opens with KEY, and what follows."""
    lines = [l.rstrip() for l in message.splitlines()]
    # An earlier "---" can be a rule.
    starts = [i for i in range(len(lines) - 1)
              if lines[i].strip() == "---" and lines[i + 1].strip().startswith(key + ":")]
    text = "\n".join(l for l in lines[starts[-1]:] if l.strip() != "```") if starts else ""
    if parse_front_matter(text)[0].get(key):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.rstrip("\n") + "\n")
    else:
        # No front matter: keep the words, mark the verdict unknown so the skill asks the agent again or stops.
        write_doc(path, {key: "unknown"}, message.strip()[:4000])


# ---------------------------------------------------------------- run state

def project_dir(hook_input=None, root=None):
    if root:
        return os.path.abspath(root)
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return os.path.abspath(env)
    if isinstance(hook_input, dict) and hook_input.get("cwd"):
        return os.path.abspath(hook_input["cwd"])
    return os.getcwd()


def tdd_root(root):
    return os.path.join(root, TDD_DIR)


def current_run(root):
    """Path of the active run folder, or None."""
    try:
        with open(os.path.join(tdd_root(root), "current"), encoding="utf-8") as f:
            run_id = f.read().strip()
    except OSError:
        return None
    if not run_id or not re.fullmatch(r"[\w.-]+", run_id):
        return None
    path = os.path.join(tdd_root(root), run_id)
    return path if os.path.isdir(path) else None


def read_phase(run):
    try:
        with open(os.path.join(run, "phase"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def write_phase(run, phase):
    with open(os.path.join(run, "phase"), "w", encoding="utf-8") as f:
        f.write(phase + "\n")


def active_run(root):
    """The active run folder if a run is in progress (phase not done/blocked), else None."""
    run = current_run(root)
    if run is None:
        return None
    phase = read_phase(run)
    if not phase or phase in INACTIVE_PHASES:
        return None
    return run


def run_mode(run):
    mode = read_doc(os.path.join(run, "00-task.md")).get("mode")
    return mode if mode in MODES else DEFAULT_MODE


def second_reviewer(run):
    """The opencode model that also reviews this run, or None."""
    return read_doc(os.path.join(run, "00-task.md")).get("second_reviewer") or None


def guard_enabled(mode):
    """Test files are locked during implementation in every mode but subagent (configuration 3)."""
    return mode in ("single", "reviewed", "locked", "lean")


def green_hook_enabled(mode):
    """The implementer's SubagentStop runs the tests in the modes that use the test script instead of a tester agent."""
    return mode in ("locked", "lean")


def load_counters(run):
    try:
        with open(os.path.join(run, "counters.json"), encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def bump(run, key, by=1):
    data = load_counters(run)
    data[key] = int(data.get(key, 0)) + by
    with open(os.path.join(run, "counters.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, sort_keys=True)
    return data[key]


def role_of(agent_type):
    """'tdd-pipeline:implementer' -> 'implementer'; no agent -> 'main'; another plugin's agent -> its full name."""
    if not agent_type:
        return "main"
    agent_type = str(agent_type)
    if ":" in agent_type:
        plugin, name = agent_type.split(":", 1)
        return name if plugin == PLUGIN else agent_type
    return agent_type


# ---------------------------------------------------------------- paths

def rel_to_root(path, root):
    """Path relative to root with forward slashes, or None if it is outside root."""
    if not path:
        return None
    p = str(path)
    if not os.path.isabs(p):
        p = os.path.join(root, p)
    p = os.path.normpath(os.path.abspath(p))
    r = os.path.normpath(os.path.abspath(root))
    try:
        rel = os.path.relpath(p, r)
    except ValueError:
        return None
    if rel == os.pardir or rel.startswith(os.pardir + os.sep):
        return None
    return rel.replace(os.sep, "/")


def test_patterns(run):
    pats = read_doc(os.path.join(run, "00-task.md")).get("test_patterns") if run else None
    if isinstance(pats, list) and pats:
        return tuple(str(p) for p in pats)
    return DEFAULT_TEST_PATTERNS


def matches_test_pattern(rel, patterns):
    if not rel:
        return False
    base = rel.rsplit("/", 1)[-1]
    for pat in patterns:
        if pat.endswith("/**"):
            prefix = pat[:-3].rstrip("/") + "/"
            if rel.startswith(prefix) or ("/" + prefix) in ("/" + rel):
                return True
        elif "/" in pat:
            if fnmatch.fnmatchcase(rel, pat):
                return True
        elif fnmatch.fnmatchcase(base, pat):
            return True
    return False


def declared_test_files(run):
    files = read_doc(os.path.join(run, "03-tests.md")).get("test_files") if run else None
    out = []
    if isinstance(files, list):
        for f in files:
            f = str(f).replace("\\", "/")
            while f.startswith("./"):
                f = f[2:]
            out.append(f)
    return out


def is_test_file(rel, run):
    if not rel or rel.startswith(TDD_DIR + "/"):
        return False
    if rel in declared_test_files(run):
        return True
    return matches_test_pattern(rel, test_patterns(run))


def walk_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            yield rel_to_root(full, root)


def read_hook_input(stream):
    raw = stream.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}
