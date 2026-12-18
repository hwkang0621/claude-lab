# tech-digest

A skill that writes a short Korean digest of technical news for a network daemon developer: Linux kernel releases,
net-next status, netlink/libnl, iproute2/tc, nftables/iptables, eBPF and cellular datapath (clat, rmnet) changes,
systemd-networkd, GDBus, SELinux, Yocto, Claude Code releases, A2A/MCP and popular Claude Code plugins.

```
/plugin install tech-digest --marketplace hwkang0621/claude-lab
```

Run it as `/tech-digest:tech-digest daily` or `/tech-digest:tech-digest weekly 2026-12-13` and give it feed items,
release notes, Slack messages or feed XML, or let a weekly run read the feeds itself. It keeps only the period's
items, drops CI and bot noise, merges duplicates, puts breaking changes under `중요` and gives every item the link it
came with. A weekly digest adds `## 업무에 닿는 변화` (what changed, impact, one check to run),
`## AI 동향과 업무 활용` (what's new, one way to use it), `## 이번 주 흐름`, `## 이번 주 아이디어` and `## 출처`, and
can be written to `reports/<ISO week>.md`.

A weekly run can be given a focus file (the reader's work area, keywords and source list). The skill reads it to
pick sources and judge impact, but never copies it into the digest, so the private details stay in the repo that
holds the file.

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
