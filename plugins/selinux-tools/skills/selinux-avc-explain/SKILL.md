---
name: selinux-avc-explain
description: Explain SELinux AVC denials and propose the smallest safe fix (relabel, boolean, port label, domain transition, then a minimal allow rule). Use when the user shares or points to lines containing "avc:  denied" or "avc: denied", type=AVC / type=USER_AVC / type=1400 / type=1107 records from audit.log, ausearch, dmesg, journalctl or logcat, or asks why SELinux blocks a process, a file, a socket or a D-Bus call, or what audit2allow output to keep.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" *)
  - Bash(python "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" *)
  - Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" *)
---

# Explain AVC denials

Each denial says: a process in domain **S** (scontext type) asked for permission **P** on class **C** of an object
labeled **T** (tcontext type), and policy had no rule `allow S T:C P`. The job is to say *why* that happened and give
the smallest change that fixes the cause. A missing allow rule is the last explanation to reach for, not the first.

## 1. Get the lines

- Pasted text or a file path: use it as is.
- Nothing given and you are on the machine that logged them, try in order and keep the first that prints lines:
  `ausearch -m AVC,USER_AVC -ts recent` (prints whole events, with SYSCALL/PATH records),
  `journalctl -b --no-pager | grep -E 'avc: +(denied|granted)'`,
  `dmesg | grep -E 'avc: +(denied|granted)'`, `grep -h avc: /var/log/audit/audit.log`.
  If none of these tools exist (common on embedded targets), ask the user to paste the lines.
- Raw `ausearch` output is better than `-i`: it keeps hex-encoded paths exact. Keep the SYSCALL and PATH lines;
  they give the executable and the full path.

## 2. Parse with the script

Run the parser instead of reading lines by eye. It deduplicates, joins SYSCALL/PATH records by event serial, decodes
hex paths and adds hints:

```
python3 "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" /path/to/audit.log
python3 "${CLAUDE_SKILL_DIR}/scripts/avc_parse.py" - <<'EOF'
<pasted lines>
EOF
```

If `python3` is not found or only opens the Microsoft Store (common on Windows, where the python.org installer adds
`python` and `py` but no `python3`), run the same command with `python`, and if that fails too, with `py -3`. Use
the first one that works for the rest of the session.

Add `--json` for machine-readable output. Exit 1 means no AVC record was found: say so and show what a valid line
looks like. If Bash or Python is unavailable, do the same by hand: group by (scontext, tcontext, tclass, perms) and
count. Explain each **unique** denial once, most frequent or most blocking first.

## 3. Find the cause, in this order

Stop at the first step that explains the denial. The script's `hints` point at the likely step.

1. **Permissive or noise.** `permissive=1` means it was allowed and only logged; it still needs a fix before
   enforcing. A denial that is harmless and repeats (probing `/proc`, `getattr` on unrelated dirs) may only need a
   `dontaudit` rule, and only after confirming the program works.
2. **Wrong file label** (hint `generic-target-label`, or a target type that belongs to another program).
   Fix the label, not the policy: `restorecon -Rv <path>` when the policy already has a file-context entry
   (`matchpathcon <path>` or `semanage fcontext -l | grep <dir>` shows the expected type). If it has none, add one with
   `semanage fcontext -a -t <type> '<dir>(/.*)?'` then `restorecon`, or put the line in the module's `.fc` file.
   Files the daemon creates at runtime need a type transition or a `tmpfiles.d` `Z` entry, because `restorecon` at
   boot won't see them.
3. **Wrong source domain** (hint `generic-source-domain`: `initrc_t`, `unconfined_service_t`, `init_t` running
   something that is not init). The program never entered its own domain: its binary lacks the `*_exec_t` label or
   the policy lacks `init_daemon_domain(<domain>_t, <domain>_exec_t)`. Fix the exec label or the transition; adding
   rules to `initrc_t` grants them to every unlabeled service.
4. **Boolean.** Many common accesses are behind a boolean. Check with `sesearch -A -s S -t T -c C -p P` (setools) or
   `audit2why` when available; a conditional rule names the boolean. Then `setsebool -P <boolean> on`.
   Name the boolean only if a tool showed it or it is a well-known one; otherwise say how to find it.
5. **Port label** (hint `port-label-or-boolean`, perms `name_bind`/`name_connect`). Check
   `semanage port -l | grep <port>`; a non-standard port gets `semanage port -a -t <type> -p tcp <port>`. Connecting
   out to another service is often a boolean (step 4).
6. **MLS/MCS level** (hint `mls-level-differs`). The types may already be allowed; the levels or categories don't
   dominate. Fix the levels the process or file runs with, not type rules.
7. **Missing rule.** Only now write policy, and only for the exact S, T, C and P in the log:
   - In a refpolicy-style module, prefer the target module's interface (for example `files_read_etc_files(S)`,
     `logging_send_syslog_msg(S)`, `<module>_dbus_chat(S)`) over a raw `allow`; interfaces keep `require` blocks and
     related permissions consistent.
   - A raw rule must name only types and permissions seen in the log. Write it as a `.te` snippet with its
     `require` block (see [reference.md](reference.md)).
   - Dangerous permissions (hint `dangerous-perm`: `execmem`, `execstack`, `sys_admin`, `sys_module`, `setenforce`,
     `relabelto`, `ptrace` …) are a code or design problem first. Explain what the code does that needs them and
     allow only as a last resort, scoped to that domain.

D-Bus (`tclass=dbus`, `USER_AVC` from dbus-daemon): see the D-Bus section of [reference.md](reference.md). A
method call needs `send_msg` from client to service and the reply needs `send_msg` back, so a fix for one direction
usually reveals the other.

## 4. Answer

For each unique denial, in this shape:

- **What was blocked:** one plain sentence (`netcfgd` could not open `/opt/netcfg/etc/netcfgd.conf` for reading).
- **Why:** the cause from step 3 and the evidence for it (the target type, the hint, the path).
- **Fix:** the commands or policy lines, smallest first. Mark which ones persist across reboot/relabel.
- **Check:** how to confirm (rerun, then `ausearch -m AVC -ts recent` shows nothing new for that pair).

Then one short note on the naive rules the script printed: say which, if any, are acceptable and that the rest
should not be applied. Never offer `setenforce 0`, a permissive domain, or a whole `audit2allow -M` module as the fix;
those hide the cause and widen access for everything in the domain.

For refpolicy module layout, Yocto/meta-selinux notes and D-Bus details, read [reference.md](reference.md).
