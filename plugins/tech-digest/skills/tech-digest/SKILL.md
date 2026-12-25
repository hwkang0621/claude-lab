---
name: tech-digest
description: Write a short Korean digest of technical news for a network daemon developer (Linux kernel releases, net-next, netlink/libnl, iproute2/tc, nftables/iptables, eBPF, mobile datapath such as clat and rmnet, systemd-networkd, GDBus, SELinux, Yocto, Claude Code, A2A/MCP and popular Claude Code plugins) from feed items, RSS/Atom feeds, release notes or Slack messages. Use when asked for a daily or weekly tech digest, a weekly report file, or to summarize a batch of these news items. Not for explaining a single tool or answering a how-to question.
argument-hint: "[daily|weekly] [YYYY-MM-DD end day]"
allowed-tools:
  - Read
  - Grep
  - Glob
  - Write
  - WebFetch
  - Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/digest_items.py" *)
  - Bash(python "${CLAUDE_SKILL_DIR}/scripts/digest_items.py" *)
  - Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/digest_items.py" *)
---

# Tech digest

Turn a pile of news into the few items that matter to someone who maintains C/C++ network daemons (libnl,
GDBus, child processes, systemd, SELinux, Yocto) and their own Claude Code plugins, and who wants to put new AI
tools to work. Period: the first word of
`$ARGUMENTS` (`daily` by default, or `weekly`); an optional date is the last day of the period.

The same skill runs locally (items pasted into the chat) and in GitHub Actions (the weekly workflow in the
private repo `hwkang0621/tech-research`, which passes feed URLs and asks for a file under `reports/` there). Steps
1–3 are the same in both.

## 0. Read the focus file, if one is named

When the request names a focus file (the weekly workflow passes `focus.md`), read it first with Read. It
describes the reader's work area, the keywords that matter most, the sources to read and what kind of AI use they
are after. Use it in steps 1, 3 and 4. It is private context: never quote it, copy its sentences or name its file
in the digest, and don't add anything to the digest only because the focus file mentions it; every item still
comes from the script's `ITEMS`.

## 1. Collect the items

- **Pasted items, Slack messages, release notes, files:** use exactly those. If the user says not to look
  anything up, don't fetch anything.
- **Feed URLs given** (or a weekly run with no items): prefer the feed form, which has dates:
  - kernel releases: `https://www.kernel.org/feeds/kdist.xml`
  - Claude Code releases: `https://github.com/anthropics/claude-code/releases.atom`
    (a `github.com/<owner>/<repo>/releases` page has the same feed at `.../releases.atom`)
  - net-next open/closed: `https://netdev.bots.linux.dev/net-next.html` is a page, not a feed: read it with
    WebFetch and add one line item such as `net-next: closed (status page, <today>) <url>`.
  - a focus file's source list: fetch every feed it lists with `--fetch`; read pages it lists with WebFetch.
    [reference.md](reference.md) has the usual feeds for each topic.
- **A list the request hands over as text** (for example popular plugin repositories from a GitHub search): pass
  it to the script as text lines, one item per line with its link.

## 2. Clean them with the script (always, before writing)

Run the script on everything you collected, even a short list where the answer looks obvious. It applies the
period window to dated items, drops CI and bot noise and empty merges, merges duplicates (the same link, or the
same release posted in two channels), tags each item's topic and marks possible breaking changes. Write the digest
only from its `ITEMS` list.

```
python3 "${CLAUDE_SKILL_DIR}/scripts/digest_items.py" --period daily - <<'EOF'
<pasted items, one per line or separated by blank lines>
EOF
python3 "${CLAUDE_SKILL_DIR}/scripts/digest_items.py" --period weekly --until 2026-12-13 kdist.xml releases.atom
python3 "${CLAUDE_SKILL_DIR}/scripts/digest_items.py" --period weekly \
  --fetch https://www.kernel.org/feeds/kdist.xml --fetch https://github.com/anthropics/claude-code/releases.atom
```

If `python3` is not found or only opens the Microsoft Store (common on Windows, where the python.org installer adds
`python` and `py` but no `python3`), run the same command with `python`, and if that fails too, with `py -3`. Use
the first one that works for the rest of the session.

- Feed XML that was pasted goes in through stdin (`-`) the same way; the script detects RSS and Atom.
- The window is the day (daily) or seven days (weekly) ending on `--until` (default: today, UTC). When the user
  names the period ("12월 7일부터 13일"), pass `--since` and `--until`. Items without a date are always kept.
- `--fetch` takes https feeds only. If a fetch fails, say which source was missing in the digest; don't guess
  its content.
- Exit 1 means nothing item-like was found: say so in one line.
- If Bash or Python is unavailable, apply the same rules by hand (see [reference.md](reference.md)).

## 3. Decide what matters

Read the `ITEMS` the script kept. `BREAKING?` is a hint from keywords, not a verdict: check the item's own text.
[reference.md](reference.md) has the topic list and what counts as an impact on the user's code.

- **중요** (at most 2): something that can break or change existing code or plans now: a mainline kernel release,
  net-next closing or opening, an incompatible iproute2/`tc`/`nft` output or option change, an rmnet, clat or
  eBPF hook change that alters packet handling, a Claude Code change to skills,
  plugins, hooks, subagents or eval tooling that needs an edit in a plugin.
- **업무에 닿는 변화** (weekly, up to 5): items on the reader's own stack, in the focus file's keywords when there is
  one: `mobile-datapath`, `netfilter`, `ebpf`, `netlink`, `iproute2` (with `tc`), and kernel or net-next items that
  carry them. Put a breaking one under 중요 instead, not in both. Only items whose 영향 you can state go here,
  even as a "가능성"; an item on these topics that would read "직접 영향은 없어 보임" (another vendor's modem driver,
  a fix for hardware the reader doesn't use) goes to the other items instead.
- **AI 동향과 업무 활용** (weekly, up to 5): `claude-code`, `ai-agents` and plugin items that bring something new
  the reader could use: a new feature, a protocol change, a plugin people are adopting. Plain bug-fix releases go
  to the other items.
- **Other items** (up to 5): the rest that touch the topics, most relevant first. In a daily digest all non-중요
  items go here.
- Each item goes in one section only, even when it fits two (a Claude Code release under 중요 is not repeated
  under AI 동향과 업무 활용; name its other changes in the same entry). The counts above are hard limits: when
  more items qualify, keep the ones with the clearest effect on the reader and move the rest to the other items,
  or leave the weakest out.
- Popular plugin repositories from a search are kept only when they help with software development (coding,
  review, testing, context or agent tooling). Leave out plugins for other fields, such as marketing, sales or
  design, as off-topic.
- Leave out what the script dropped or put outside the window, and anything off-topic. Don't name those
  items anywhere in the digest, not even to say they were left out; `## 출처` may give only their count.

## 4. Write

Korean, plain sentences. Every item carries the link the script printed for it; an item printed with
`NONE GIVEN` is written without a link. Never invent a version number, date or link, and never add an item that
is not in the script's `ITEMS`.

**Daily (in the chat):**
1. First line: how many items matter and the most important one, in one sentence.
2. `중요` heading, then its items: what changed, what it means for the user's daemons or plugins, link.
3. `그 밖에` heading, then one line per item: what changed, whether it touches the user's code, link.
4. If nothing matters: one line that says so, and nothing else.

**Weekly**, in this order:
1. a title line `# 주간 기술 동향 <ISO week> (<first day> ~ <last day>)`, using the script's `window` line;
2. `## 중요` as in the daily digest;
3. `## 업무에 닿는 변화`: for each item, a bold title with its link, then three short lines:
   `- 무엇이 바뀌었나:` what the item itself says changed;
   `- 영향:` what it can change for a daemon that configures addresses, routes, rules, qdiscs, firewall rules or
   a cellular datapath (parsing `ip`/`tc`/`nft` output, netlink attributes, libnl API, clat/464xlat, rmnet,
   eBPF programs); an item where nothing applies belongs under `그 밖에` (step 3), not here;
   `- 확인할 것:` one concrete check the reader can do (a command, an API to look at, a test to run).
   When nothing fits, write one line saying there was nothing this week;
4. `## AI 동향과 업무 활용`: for each item, a bold title with its link, then `- 새로운 점:` and `- 써 볼 방법:`
   one concrete way to use it in daemon development (a hook, a review subagent, an MCP server over a tool the
   reader already uses, an automation in CI). When nothing fits, one line saying so;
5. `## 그 밖에`: one line per other item;
6. `## 이번 주 흐름`: one or two sentences on what the week's items have in common, only from those items;
7. `## 이번 주 아이디어`: one or two small ideas worth trying, each one sentence that names the items it comes
   from. Ideas are suggestions built only on this week's items; don't present them as news;
8. last, `## 출처`: the feeds, pages and lists read, any source that could not be read, and how many items were
   left out (a count, no names or versions).

`영향` and `써 볼 방법` are your reading of the item, so keep them to what the item supports and say "가능성" when
you are not sure. [reference.md](reference.md) lists what counts as touching the reader's code.

When the request asks for a file (`reports/<week>.md` in GitHub Actions), write exactly that content to the file
with Write and keep the chat reply to one line saying where it is.
