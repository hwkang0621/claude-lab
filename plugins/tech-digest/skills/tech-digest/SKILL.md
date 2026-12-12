---
name: tech-digest
description: Write a short Korean digest of technical news (Linux kernel releases, netdev and iproute2 changes, Claude Code releases) from feeds, release notes or Slack messages given as input. Use when asked for a daily or weekly tech digest or a summary of these sources.
argument-hint: "[daily|weekly]"
---

# Tech digest

Write a digest of the items given (or fetched) for the period in `$ARGUMENTS` (default: daily).
Write in Korean, in plain sentences.

## What matters (pick these first)
- netlink, rtnetlink, libnl, genetlink changes
- iproute2 (`ip`, `tc`, `bridge`) behaviour or option changes
- systemd-networkd, GDBus/GLib, SELinux, Yocto/BitBake changes that affect network daemons
- Linux kernel stable and mainline releases; net-next open or closed
- Claude Code changes to skills, plugins, hooks, subagents, Bedrock support

## Format
1. First line: how many items matter and the most important one, in one sentence.
2. "중요" section: at most 2 items that could break or change existing code (a release, net-next closing,
   an incompatible Claude Code change).
3. Up to 5 more items, one line each: what changed, whether it touches the user's daemons or plugins, link.
4. Weekly digest only: a closing line on trends across the week.

## Rules
- Every item carries its source link. Never invent a version number, date or link.
- If nothing matters, say so in one line.
- Leave out items that are only CI noise, merges with no description, or bot messages.
