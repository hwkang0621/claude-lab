# tech-digest

A skill that writes a short Korean digest of technical news for a network daemon developer: Linux kernel releases,
net-next status, netlink/libnl and iproute2 changes, systemd-networkd, GDBus, SELinux, Yocto and Claude Code
releases.

```
/plugin install tech-digest --marketplace hwkang0621/claude-lab
```

Run it as `/tech-digest:tech-digest daily` or `/tech-digest:tech-digest weekly 2026-12-13` and give it feed items,
release notes, Slack messages or feed XML, or let a weekly run read the feeds itself. It keeps only the period's
items, drops CI and bot noise, merges duplicates, puts breaking changes under `중요` and gives every item the link it
came with. A weekly digest adds `## 이번 주 흐름` and `## 출처` and can be written to `reports/<ISO week>.md`.

The same skill is used locally and by the weekly workflow in the private repo `hwkang0621/tech-research`
(Fridays), which checks out this marketplace, installs the plugin and writes `reports/<ISO week>.md` there.

## Item script

`skills/tech-digest/scripts/digest_items.py` (Python 3 standard library only) does the mechanical part: it reads
RSS 2.0 / Atom XML or plain text (numbered lists, chat messages, "title URL" lines), applies the daily or weekly
window to dated items, drops noise, merges duplicates and tags topics. You can run it yourself:

```
python3 skills/tech-digest/scripts/digest_items.py --period weekly --until 2026-12-13 kdist.xml releases.atom
python3 skills/tech-digest/scripts/digest_items.py --period weekly --fetch https://www.kernel.org/feeds/kdist.xml --json
pbpaste | python3 skills/tech-digest/scripts/digest_items.py -
```

`--fetch` reads https feeds only. Topic and noise rules are in `skills/tech-digest/reference.md`.

## Tests
- Script unit tests: `python3 -I tests/test_digest_items.py` (CI runs them in `validate.yml`).
- Evals: `evals/` holds `claude plugin eval` cases. They need Bash for the script, so grant it:
  `claude plugin eval . --ablation none --runs 1 --allow-tools Bash` (needs the sandbox; on Linux install
  `bubblewrap` and `socat`). Each run is a real Claude call.
