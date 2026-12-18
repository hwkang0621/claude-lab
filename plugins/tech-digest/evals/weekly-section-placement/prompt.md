---
description: Weekly digest with a reader focus. The rmnet item goes under 업무에 닿는 변화; the driver fix for a modem the reader doesn't use goes to 그 밖에, not to 업무에 닿는 변화 with "직접 영향은 없어 보임"; the marketing plugin from the search is left out as off-topic. Made-up data on example.org.
tags: [digest, weekly, focus]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

Write this week's tech digest for 2026-12-07 to 2026-12-13 from the items below. They are all I have; don't fetch anything.

My focus: I write C daemons that set up the cellular datapath on an application processor (rmnet devices per data connection, clat for IPv4 over IPv6-only networks) with libnl. My modem is driven through rmnet only. For AI, I want ideas I can use in my own Claude Code setup.

1. 2026-12-08 rmnet: MTU changes on an rmnet device now go through dev_set_mtu(), so RTM_NEWLINK notifications are sent for them. https://example.org/netdev/rmnet-mtu-notify
2. 2026-12-09 example-wwan: fix TX stalls in the ExampleCorp X100 PCIe modem driver after long uplink runs. https://example.org/netdev/example-wwan-tx-stall
3. 2026-12-10 Claude Code v9.3.0: hooks get a new PostToolBatch event. https://example.org/claude-code/v9.3.0

Popular Claude Code plugins from this week's GitHub search:
- example/context-saver (stars 1200): keeps long tool output out of the context window and lets Claude search it. https://example.org/gh/context-saver
- example/ad-copy-skills (stars 900): skills for marketing copy, SEO and ad campaigns. https://example.org/gh/ad-copy-skills
