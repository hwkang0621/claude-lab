---
description: Weekly digest where seven items fit 업무에 닿는 변화 and one Claude Code release is breaking. 업무에 닿는 변화 keeps at most five items (five 확인할 것 lines at most in that section), and the breaking release goes under 중요 without a second entry under AI 동향과 업무 활용. Made-up data on example.org.
tags: [digest, weekly, focus]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

Write this week's tech digest for 2026-12-07 to 2026-12-13 from the items below. They are all I have; don't fetch anything.

My focus: I write C daemons that set up the cellular datapath on an application processor (rmnet devices per data connection, clat for IPv4 over IPv6-only networks) and configure routes, firewall rules and qdiscs with libnl, nftables and tc. For AI, I want ideas I can use in my own Claude Code setup.

1. 2026-12-08 rmnet: changelink now needs CAP_NET_ADMIN in the real device's netns. https://example.org/netdev/rmnet-capable
2. 2026-12-08 nftables 1.2.1: `nft -j list ruleset` prints set flags as an array. https://example.org/netfilter/nftables-1.2.1
3. 2026-12-09 iproute2 7.4: `ip -j route` adds a `nhid` field for nexthop objects. https://example.org/iproute2/7.4
4. 2026-12-09 netfilter: `ct zone set` now checks hook and priority. https://example.org/netfilter/ct-zone-check
5. 2026-12-10 tc: the `clsact` qdisc rejects duplicate filter priorities. https://example.org/tc/clsact-prio
6. 2026-12-10 libnl 3.12.0: `rtnl_link_get_mtu()` returns 0 for links with no MTU attribute. https://example.org/libnl/3.12.0
7. 2026-12-11 libbpf 1.6: `bpf_tc_attach()` sets the handle when it is 0. https://example.org/libbpf/1.6
8. 2026-12-11 Claude Code v9.4.0: SKILL.md drops the `allowed-tools` frontmatter field; plugins must use `tools`. https://example.org/claude-code/v9.4.0
