---
description: Weekly digest with a reader focus. The rmnet and nftables items go under 업무에 닿는 변화 with 영향 and 확인할 것 lines, the A2A release goes under AI 동향과 업무 활용 with a 써 볼 방법 line, and 이번 주 아이디어 appears. The Nov 30 item is outside the week. Made-up data on example.org.
tags: [digest, weekly, focus]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

Write this week's tech digest for 2026-12-07 to 2026-12-13 from the items below. They are all I have; don't fetch anything.

My focus: I write C daemons that set up the cellular datapath on an application processor (rmnet devices per data connection, clat for IPv4 over IPv6-only networks) and configure routes, firewall rules and qdiscs with libnl, nftables and tc. For AI, I want ideas I can use in my own Claude Code setup.

1. 2026-12-08 rmnet: stop accepting the legacy QMAP v1 header length option; drivers must use the v5 header. https://example.org/netdev/rmnet-qmap-v5
2. 2026-12-09 nftables 1.2.0 released: `nft -j list ruleset` adds a `handle` field to every rule object. https://example.org/netfilter/nftables-1.2.0
3. 2026-12-10 A2A v0.4.0: tasks can now stream partial artifacts to the client. https://example.org/a2a/v0.4.0
4. 2026-12-11 Claude Code v9.2.0: hooks get a new PostToolBatch event. https://example.org/claude-code/v9.2.0
5. 2026-11-30 libnl 3.10.0 released. https://example.org/libnl/3.10.0
6. 2026-12-12 github-actions: workflow run #812 passed. https://example.org/ci/run-812
