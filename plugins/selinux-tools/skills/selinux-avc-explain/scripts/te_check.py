#!/usr/bin/env python3
"""Check proposed SELinux policy before it is shown as a fix.

Compiles a .te module (or bare rules, wrapped into one) with the real tools, so a typo in a type,
class or permission, or a syntax error, is caught by the toolchain instead of by eye. Python 3
standard library only; every SELinux tool is optional and a check whose tool is missing is reported
as skipped, never as passed.

    te_check.py [--policy FILE] [--json] [FILE | -]

Checks, in order:
  compile    checkmodule -M -m: syntax, and every class/permission used must be in the require block.
  names      with a binary policy (--policy, e.g. a Yocto build's policy.33, or the running policy):
             every required type, class and permission must exist in it (seinfo).
  interfaces refpolicy interface calls such as files_read_etc_files(netcfgd_t) need m4 and the policy
             headers: built with /usr/share/selinux/devel/Makefile when it exists.

Bare rules (no `module` line) get a generated `module` and `require` block. That require block lists
whatever the rules use, so without a policy only syntax is really checked; say so.

Exit status: 0 every check that ran passed, 1 a check failed, 2 usage or input error,
3 no check could run (tools missing).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

DEVEL_MAKEFILE = "/usr/share/selinux/devel/Makefile"
RUNNING_POLICY = "/sys/fs/selinux/policy"

COMMENT_RE = re.compile(r"#.*$", re.M)
MODULE_RE = re.compile(r"^\s*(?:policy_)?module\s*\(?\s*([A-Za-z_][\w]*)", re.M)
ALLOW_RE = re.compile(
    r"\b(allow|auditallow|dontaudit|neverallow)\s+(\{[^}]*\}|[\w$-]+)\s+(\{[^}]*\}|[\w$-]+)\s*:\s*"
    r"(\{[^}]*\}|\w+)\s+(\{[^}]*\}|[\w*~]+)\s*;")
TRANS_RE = re.compile(r"\btype_transition\s+(\w+)\s+(\w+)\s*:\s*(\w+)\s+(\w+)")
REQUIRE_RE = re.compile(r"\b(?:require|gen_require\s*\(\s*`?)\s*\{")
REQ_TYPE_RE = re.compile(r"\b(?:type|attribute)\s+([\w,\s]+?);")
REQ_CLASS_RE = re.compile(r"\bclass\s+(\w+)\s*(\{[^}]*\}|\w+)\s*;")
IFACE_RE = re.compile(r"^\s*([a-z][a-z0-9]*_[a-z0-9_]+)\s*\(", re.M)
KEYWORDS = {"allow", "auditallow", "dontaudit", "neverallow", "type_transition", "require",
            "gen_require", "module", "policy_module", "optional_policy", "tunable_policy",
            "ifdef", "ifndef", "type", "attribute", "class", "role", "typeattribute"}


def words(group):
    return [w for w in re.split(r"[\s{}]+", group) if w and w not in ("self", "*", "~")]


def uses(text):
    """Types, and class -> permissions, used by rules in the text."""
    text = COMMENT_RE.sub("", text)
    types, classes = set(), {}
    for _, src, tgt, cls, perms in ALLOW_RE.findall(text):
        types.update(words(src))
        types.update(words(tgt))
        for c in words(cls):
            classes.setdefault(c, set()).update(words(perms))
    for src, tgt, cls, new in TRANS_RE.findall(text):
        types.update([src, tgt, new])
        classes.setdefault(cls, set())
    return types, classes


def require_blocks(text):
    """Bodies of require { ... } blocks, with nested class permission sets kept."""
    for m in REQUIRE_RE.finditer(text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        yield text[m.end():i - 1]


def required(text):
    """Types and class -> permissions named in require blocks."""
    text = COMMENT_RE.sub("", text)
    types, classes = set(), {}
    for block in require_blocks(text):
        for group in REQ_TYPE_RE.findall(block):
            types.update(t.strip() for t in group.split(",") if t.strip())
        for cls, perms in REQ_CLASS_RE.findall(block):
            classes.setdefault(cls, set()).update(words(perms))
    return types, classes


def interfaces(text):
    text = COMMENT_RE.sub("", text)
    return sorted({m for m in IFACE_RE.findall(text) if m not in KEYWORDS})


def wrap_bare_rules(text, name="te_check"):
    types, classes = uses(text)
    lines = [f"module {name} 1.0;", "", "require {"]
    lines += [f"\ttype {t};" for t in sorted(types)]
    for cls in sorted(classes):
        perms = sorted(classes[cls])
        lines.append(f"\tclass {cls} {{ {' '.join(perms)} }};" if perms else f"\tclass {cls};")
    lines += ["}", "", text.strip(), ""]
    return "\n".join(lines)


def run(cmd, cwd=None, timeout=60):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)
    return p.returncode, (p.stdout + p.stderr).strip()


def check_compile(text, workdir):
    tool = shutil.which("checkmodule")
    if not tool:
        return {"check": "compile", "status": "skipped", "detail": "checkmodule not found (package checkpolicy)"}
    m = MODULE_RE.search(text)
    name = m.group(1) if m else "te_check"
    src = os.path.join(workdir, f"{name}.te")
    with open(src, "w", encoding="utf-8") as f:
        f.write(text)
    rc, out = run([tool, "-M", "-m", "-o", os.path.join(workdir, f"{name}.mod"), src], cwd=workdir)
    return {"check": "compile", "status": "passed" if rc == 0 else "failed", "detail": out}


def check_names(text, policy):
    """Every required type, class and permission exists in the binary policy."""
    if not policy:
        return {"check": "names", "status": "skipped", "detail": "no binary policy (use --policy)"}
    tool = shutil.which("seinfo")
    if not tool:
        return {"check": "names", "status": "skipped", "detail": "seinfo not found (package setools)"}
    types, classes = required(text)
    u_types, u_classes = uses(text)
    types |= u_types
    for c, p in u_classes.items():
        classes.setdefault(c, set()).update(p)
    missing = []
    for t in sorted(types):
        rc, out = run([tool, policy, "-t", t])
        if rc != 0 and "Traceback" in out:
            return {"check": "names", "status": "skipped", "detail": "seinfo does not run here: " + out.splitlines()[-1]}
        if rc != 0 or t not in out:
            missing.append(f"type {t}")
    for cls in sorted(classes):
        rc, out = run([tool, policy, "-c", cls, "-x"])
        if rc != 0 or cls not in out:
            missing.append(f"class {cls}")
            continue
        known = set(re.findall(r"[a-z_]+", out))
        missing += [f"permission {cls}:{p}" for p in sorted(classes[cls]) if p not in known]
    if missing:
        return {"check": "names", "status": "failed", "detail": "not in policy: " + ", ".join(missing)}
    return {"check": "names", "status": "passed", "detail": f"{len(types)} types, {len(classes)} classes found"}


def check_interfaces(text, workdir):
    calls = interfaces(text)
    if not calls:
        return None
    if not os.path.exists(DEVEL_MAKEFILE) or not shutil.which("make"):
        return {"check": "interfaces", "status": "skipped",
                "detail": f"not built: {', '.join(calls)} need {DEVEL_MAKEFILE} (policy development headers)"}
    m = MODULE_RE.search(text)
    name = m.group(1) if m else "te_check"
    with open(os.path.join(workdir, f"{name}.te"), "w", encoding="utf-8") as f:
        f.write(text)
    rc, out = run(["make", "-f", DEVEL_MAKEFILE, f"{name}.pp"], cwd=workdir, timeout=180)
    return {"check": "interfaces", "status": "passed" if rc == 0 else "failed", "detail": out[-2000:]}


def check(text, policy=None):
    bare = not MODULE_RE.search(text)
    results = []
    notes = []
    calls = interfaces(text)
    with tempfile.TemporaryDirectory(prefix="te_check_") as workdir:
        if calls:
            # Interface calls are m4 macros: checkmodule alone can't read them.
            r = check_interfaces(text, workdir)
            results.append(r)
        else:
            module = wrap_bare_rules(text) if bare else text
            if bare:
                notes.append("bare rules: wrapped with a generated require block, so without a policy only syntax is checked")
            results.append(check_compile(module, workdir))
        results.append(check_names(text if not bare else wrap_bare_rules(text), policy))
    return results, notes


def exit_code(results):
    ran = [r for r in results if r and r["status"] != "skipped"]
    if any(r["status"] == "failed" for r in ran):
        return 1
    return 0 if ran else 3


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="Compile and name-check proposed SELinux policy.")
    p.add_argument("file", nargs="?", default="-")
    p.add_argument("--policy", help="binary policy to check names against (default: the running one, if any)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    try:
        text = sys.stdin.read() if a.file == "-" else open(a.file, encoding="utf-8").read()
    except OSError as e:
        print(f"te_check: {e}", file=sys.stderr)
        return 2
    if not text.strip():
        print("te_check: empty input", file=sys.stderr)
        return 2
    policy = a.policy or (RUNNING_POLICY if os.path.exists(RUNNING_POLICY) else None)
    results, notes = check(text, policy)
    results = [r for r in results if r]
    code = exit_code(results)
    if a.json:
        print(json.dumps({"results": results, "notes": notes, "exit": code}, indent=2))
    else:
        for r in results:
            print(f"[{r['status']}] {r['check']}: {r['detail']}" if r["detail"] else f"[{r['status']}] {r['check']}")
        for n in notes:
            print(f"note: {n}")
        if code == 3:
            print("note: no check could run; say the policy was not compiled")
    return code


if __name__ == "__main__":
    sys.exit(main())
