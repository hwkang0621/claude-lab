---
name: tech-digest
description: Write a short Korean digest of technical news for a network daemon developer (Linux kernel releases, net-next, netlink/libnl, iproute2, systemd-networkd, GDBus, SELinux, Yocto, Claude Code releases) from feed items, RSS/Atom feeds, release notes or Slack messages. Use when asked for a daily or weekly tech digest, a weekly report file, or to summarize a batch of these news items. Not for explaining a single tool or answering a how-to question.
argument-hint: "[daily|weekly] [YYYY-MM-DD end day]"
allowed-tools:
  - Read
  - Grep
  - Glob
  - Write
  - WebFetch
  - Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/digest_items.py" *)
---

# Tech digest

Turn a pile of news into the few items that matter to someone who maintains C/C++ network daemons (libnl,
GDBus, child processes, systemd, SELinux, Yocto) and their own Claude Code plugins. Period: the first word of
`$ARGUMENTS` (`daily` by default, or `weekly`); an optional date is the last day of the period.

The same skill runs on a laptop (items pasted into the chat) and in GitHub Actions (the weekly workflow in the
private repo `hwkang0621/tech-research`, which passes feed URLs and asks for a file under `reports/` there). Steps
1–3 are the same in both.

## 1. Collect the items

- **Pasted items, Slack messages, release notes, files:** use exactly those. If the user says not to look
  anything up, don't fetch anything.
- **Feed URLs given** (or a weekly run with no items): prefer the feed form, which has dates:
  - kernel releases: `https://www.kernel.org/feeds/kdist.xml`
  - Claude Code releases: `https://github.com/anthropics/claude-code/releases.atom`
    (a `github.com/<owner>/<repo>/releases` page has the same feed at `.../releases.atom`)
  - net-next open/closed: `https://netdev.bots.linux.dev/net-next.html` is a page, not a feed: read it with
    WebFetch and add one line item such as `net-next: closed (status page, <today>) <url>`.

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

- Feed XML that was pasted goes in through stdin (`-`) the same way; the script detects RSS and Atom.
- The window is the day (daily) or seven days (weekly) ending on `--until` (default: today, UTC). When the user
  names the period ("12월 7일부터 13일"), pass `--since` and `--until`. Items without a date are always kept.
- `--fetch` takes https feeds only. If a fetch fails, say which source was missing in the digest; don't guess
  its content.
- Exit 1 means nothing item-like was found: say so in one line.
- If Bash or python3 is unavailable, apply the same rules by hand (see [reference.md](reference.md)).

## 3. Decide what matters

Read the `ITEMS` the script kept. `BREAKING?` is a hint from keywords, not a verdict: check the item's own text.
[reference.md](reference.md) has the topic list and what counts as an impact on the user's code.

- **중요** (at most 2): something that can break or change existing code or plans now: a mainline kernel release,
  net-next closing or opening, an incompatible iproute2 output or option change, a Claude Code change to skills,
  plugins, hooks, subagents or eval tooling that needs an edit in a plugin.
- **Other items** (up to 5): the rest that touch the topics, most relevant first.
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

**Weekly:** the same sections, plus:
- a title line `# 주간 기술 동향 <ISO week> (<first day> ~ <last day>)`, using the script's `window` line;
- after the items, `## 이번 주 흐름`: one or two sentences on what the week's items have in common, only from
  those items;
- last, `## 출처`: the feeds or channels read, any source that could not be read, and how many items were left
  out (a count, no names or versions).

When the request asks for a file (`reports/<week>.md` in GitHub Actions), write exactly that content to the file
with Write and keep the chat reply to one line saying where it is.
