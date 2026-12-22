# selinux-tools

SELinux helpers for embedded Linux work.

```
/plugin install selinux-tools --marketplace hwkang0621/claude-lab
```

- `selinux-avc-explain` skill: reads AVC denials (audit.log, `ausearch`, dmesg, journalctl, logcat, dbus-daemon `USER_AVC`), explains each unique denial and proposes the smallest fix in this order: relabel, domain transition, boolean, port label, MLS level, and only then a minimal allow rule or refpolicy interface. It warns against applying whole `audit2allow` output.

The skill runs `scripts/avc_parse.py` (Python 3 standard library only) to deduplicate denials, join SYSCALL/PATH records and add hints. It needs no audit tools; you can also run it yourself:

```
python3 skills/selinux-avc-explain/scripts/avc_parse.py /var/log/audit/audit.log
python3 skills/selinux-avc-explain/scripts/avc_parse.py --source netcfgd_t /var/log/audit/audit.log
journalctl -b --no-pager | grep 'avc:' | python3 skills/selinux-avc-explain/scripts/avc_parse.py --json
```

A log with more than 40 different denials is printed as a summary of about 24 KB at most. `--source`, `--target`, `--class` and `--comm` narrow it down to full records; `--details` prints everything.

Before answering, the skill checks every policy it proposes with `scripts/te_check.py` (also standard library only):

```
python3 skills/selinux-avc-explain/scripts/te_check.py - <<'EOF'
allow netcfgd_t self:netlink_route_socket nlmsg_write;
EOF
python3 skills/selinux-avc-explain/scripts/te_check.py --policy tmp/work/.../policy.33 netcfgd.te
```

- `compile`: `checkmodule -M -m` (from `checkpolicy`). Bare rules are wrapped in a module with a generated `require` block, so only syntax is checked.
- `names`: `seinfo` (from `setools`) looks up the types, classes and permissions in the target policy (`--policy`, or `/sys/fs/selinux/policy` on the device).
- `interfaces`: refpolicy interface calls are built only when `/usr/share/selinux/devel/Makefile` exists.

A check whose tool is missing is reported as skipped. Exit codes: 0 pass, 1 fail, 2 usage error, 3 no check could run.

## Tests
- Unit tests: `python3 -I tests/test_avc_parse.py` and `python3 -I tests/test_te_check.py` (CI runs them in `validate.yml`; the compile test is skipped when `checkmodule` is missing).
- Evals: `evals/` holds `claude plugin eval` cases. They need Bash for the parser, so grant it:
  `claude plugin eval . --ablation none --runs 1 --allow-tools Bash` (needs the sandbox; on Linux install `bubblewrap` and `socat`).
