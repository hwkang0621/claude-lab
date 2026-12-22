---
name: selinux-avc-explain
description: Explain SELinux AVC denials and propose the smallest safe fix (relabel, boolean, port label, domain transition, then a minimal allow rule), checked by compiling it. Use when the user shares or points to lines containing "avc:  denied" or "avc: denied", type=AVC / type=USER_AVC / type=1400 / type=1107 records from audit.log, ausearch, dmesg, journalctl or logcat, or asks why SELinux blocks a process, a file, a socket or a D-Bus call, or what audit2allow output to keep.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" *)
  - Bash(python "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" *)
  - Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" *)
  - Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/te_check.py" *)
  - Bash(python "${CLAUDE_SKILL_DIR}/scripts/te_check.py" *)
  - Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/te_check.py" *)
---

# Explain AVC denials

You already know SELinux. This skill adds two scripts and a few rules: parse the log with one, and compile every
policy line you propose with the other before you show it.

## 1. Parse

Run the parser on every log, even a single pasted line, instead of reading denials by eye:

```
python3 "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" /path/to/audit.log     # or "-" with the lines on stdin
```

A log with many different denials comes back as a summary, one line per source type, target type and class. Narrow it
down with `--source netcfgd_t` (also `--target`, `--class`, `--comm`) to get full records, every path and the
matching rules.

It deduplicates, joins SYSCALL/PATH records by serial, decodes hex paths and adds hints. Explain each **unique**
denial once, most frequent or most blocking first. No lines given and you are on the logging machine: try
`ausearch -m AVC,USER_AVC -ts recent`, then `journalctl -b | grep avc:`, then `dmesg | grep avc:`. If `python3` is
missing or opens the Microsoft Store, use `python`, then `py -3`.

## 2. Find the cause

Stop at the first that fits: permissive or harmless noise (`dontaudit` only after the program works) → wrong file
label (relabel, `.fc` entry) → wrong source domain (a generic init domain, or the `comm`/`exe` of one program running
in another program's domain: a missing domain transition) → boolean → port label → MLS level → missing rule, written
for the exact S, T, C, P in the log, preferring the target module's interface. Dangerous permissions (`execmem`,
`sys_admin`, `setenforce`, `relabelto`, `ptrace` …) are a design problem first. Commands per cause, D-Bus and Yocto
notes: [reference.md](reference.md).

## 3. Verify before answering

Pass every policy you propose (bare rules, or a module with its `require` block) on stdin:

```
python3 "${CLAUDE_SKILL_DIR}/scripts/te_check.py" [--policy /path/to/policy.NN] - <<'EOF'
<the rules or module>
EOF
```

- `--policy`: the binary policy the target uses (a Yocto build has it under the image's `etc/selinux/*/policy/`);
  the running one is used by default. Only with a policy are type, class and permission names checked.
- `[failed]`: fix the policy and run it again. Never show a failed rule as the fix.
- `[skipped]` for every check (exit 3): say plainly that the policy was not compiled and which tool was missing.
- Relabel, boolean and port fixes need no check.

## 4. Answer

Per unique denial: **What was blocked** (one sentence), **Why** (cause and its evidence), **Fix** (smallest first,
mark what persists), **Check** (how to confirm). Then one line on `te_check.py`'s result. Never offer
`setenforce 0`, a permissive domain or a whole `audit2allow -M` module as the fix.
