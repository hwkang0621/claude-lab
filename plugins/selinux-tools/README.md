# selinux-tools

SELinux helpers for embedded Linux work.

```
/plugin install selinux-tools --marketplace hwkang0621/claude-lab
```

- `selinux-avc-explain` skill: reads AVC denials (audit.log, `ausearch`, dmesg, journalctl, logcat, dbus-daemon `USER_AVC`), explains each unique denial and proposes the smallest fix in this order: relabel, domain transition, boolean, port label, MLS level, and only then a minimal allow rule or refpolicy interface. It warns against applying whole `audit2allow` output.

The skill runs `scripts/avc_parse.py` (Python 3 standard library only) to deduplicate denials, join SYSCALL/PATH records and add hints. It needs no audit tools; you can also run it yourself:

```
python3 skills/selinux-avc-explain/scripts/avc_parse.py /var/log/audit/audit.log
journalctl -b --no-pager | grep 'avc:' | python3 skills/selinux-avc-explain/scripts/avc_parse.py --json
```

## Tests
- Parser unit tests: `python3 -I tests/test_avc_parse.py` (CI runs them in `validate.yml`).
- Evals: `evals/` holds `claude plugin eval` cases. They need Bash for the parser, so grant it:
  `claude plugin eval . --ablation none --runs 1 --allow-tools Bash` (needs the sandbox; on Linux install `bubblewrap` and `socat`).
