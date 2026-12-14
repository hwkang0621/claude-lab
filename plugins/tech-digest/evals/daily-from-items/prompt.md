---
description: tech-digest should run its item script, then write a Korean digest with a 중요 section, keep only the links it was given, and drop CI noise and empty merges. The items are made-up test data on example.org.
tags: [digest, smoke]
runs: 2
max_turns: 8
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

Make today's tech digest from these items. They are all I have; don't look anything up.

1. net-next is closed for the merge window; only fixes go to net until it reopens. https://example.org/netdev/net-next-closed
2. iproute2: `ip route show` now prints routes sorted by metric by default; scripts that parse the old order may break. https://example.org/iproute2/route-show-order
3. Claude Code: plugin hooks get a new `session_source` field in their input JSON. https://example.org/claude-code/hooks-session-source
4. libnl: new helper to read the link's permanent address. https://example.org/libnl/permaddr-helper
5. ci-bot: Build #4521 passed on main. https://example.org/ci/build-4521
6. Merge branch 'misc-cleanups' (no description). https://example.org/git/merge-misc-cleanups
